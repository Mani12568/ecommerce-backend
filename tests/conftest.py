import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401  (loads every model so create_all sees all tables)
from app.core.config import settings
from app.db.session import Base, get_db
from app.main import app


def _require_safe_test_database() -> str:
    if not settings.TEST_DATABASE_URL:
        pytest.exit("TEST_DATABASE_URL is not set in .env", returncode=2)

    test_url = make_url(settings.TEST_DATABASE_URL)
    main_url = make_url(settings.DATABASE_URL)
    if (test_url.host, test_url.database) == (main_url.host, main_url.database):
        pytest.exit(
            "TEST_DATABASE_URL points at your real database. Refusing to run.",
            returncode=2,
        )
    if "test" not in (test_url.database or "").lower():
        pytest.exit(
            "The test database name must contain 'test'. Refusing to run.",
            returncode=2,
        )
    return settings.TEST_DATABASE_URL


@pytest.fixture(scope="session")
def engine():
    url = _require_safe_test_database()
    test_engine = create_engine(url, pool_pre_ping=True)
    Base.metadata.drop_all(test_engine)
    Base.metadata.create_all(test_engine)
    yield test_engine
    test_engine.dispose()


@pytest.fixture(autouse=True)
def clean_database(engine):
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@pytest.fixture
def db_session(engine):
    TestSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = TestSession()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def client(engine):
    TestSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_get_db():
        session = TestSession()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def make_user(client, db_session):
    def _make(email: str, password: str = "password123", admin: bool = False) -> dict:
        response = client.post(
            "/auth/register",
            json={"email": email, "full_name": "Test User", "password": password},
        )
        assert response.status_code == 201, response.text
        if admin:
            db_session.execute(
                text("UPDATE users SET role = 'ADMIN' WHERE email = :email"),
                {"email": email},
            )
            db_session.commit()
        login = client.post(
            "/auth/login", data={"username": email, "password": password}
        )
        assert login.status_code == 200, login.text
        return {"Authorization": f"Bearer {login.json()['access_token']}"}

    return _make


@pytest.fixture
def customer_headers(make_user):
    return make_user("customer@example.com")


@pytest.fixture
def admin_headers(make_user):
    return make_user("admin@example.com", admin=True)
@pytest.fixture
def sample_product(client, admin_headers):
    category = client.post(
        "/categories", json={"name": "Kurtis"}, headers=admin_headers
    )
    assert category.status_code == 201, category.text

    product = client.post(
        "/products",
        json={
            "name": "Cotton Straight Kurti",
            "brand": "Family Collection",
            "fabric": "Cotton",
            "price": "799.00",
            "category_id": category.json()["id"],
            "variants": [
                {"sku": "KUR-BLU-M", "size": "M", "color": "Blue", "stock": 5},
                {"sku": "KUR-BLU-L", "size": "L", "color": "Blue", "stock": 1},
            ],
        },
        headers=admin_headers,
    )
    assert product.status_code == 201, product.text
    data = product.json()
    return {
        "product_id": data["id"],
        "variants": {v["sku"]: v["id"] for v in data["variants"]},
    }