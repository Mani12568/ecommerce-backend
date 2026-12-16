from fastapi import Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.routers import auth, categories, users

app = FastAPI(title="E-Commerce Backend", version="0.1.0")

app.include_router(auth.router)
app.include_router(users.router)
app.include_router(categories.router)


@app.get("/health")
def health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ok", "database": "connected"}