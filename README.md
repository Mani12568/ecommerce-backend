# E-Commerce Backend

This is the backend for Sonal Drape Studio, my family's women's clothing shop. I built it with FastAPI and PostgreSQL to learn how a real online shop works behind the scenes: carts, orders, stock and payments.

It is only an API, so there is no frontend. You can try everything through the Swagger docs that FastAPI generates.

## Live demo

The API is deployed on Render's free plan, with the database on Neon:

**https://ecommerce-backend-rdbc.onrender.com/docs**

The free plan puts the service to sleep after 15 minutes without traffic, so the first request after a break can take up to a minute while it wakes up. After that it responds normally.

To try it, register a customer account with `POST /auth/register`, log in with the Authorize button, add a product to the cart, and check out. Paying for an order uses `POST /payments/mock-pay`, which pretends to be the gateway's checkout popup.

## What it does

- People can register and log in. There are two roles, customer and admin.
- Admins add categories and products. Every product has variants, one for each size and colour, and each variant has its own stock. A kurti in blue M and the same kurti in blue L are two separate rows.
- Customers can search and filter products by name, category, price, size, colour, and whether they are in stock.
- Customers have a cart. The cart only stores what they picked. Prices always come from the database, never from the request.
- Checkout turns the cart into an order. The stock is reduced at that moment, and the price, size and colour are copied into the order so later changes don't affect old orders.
- Orders move through these states: pending, paid, shipped, delivered. They can also be cancelled or failed. Anything outside the allowed paths is rejected.
- Customers can pay for a pending order. A payment is only accepted if its signature is valid.

## The parts I spent the most time on

**Stopping two people from buying the last piece.** At checkout I lock the stock rows with `SELECT ... FOR UPDATE`, so a second buyer waits and then sees the updated stock. I lock them in id order so two orders can't get stuck waiting for each other. The database also has a check that stock can never go below zero, in case my code ever has a bug.

**Not losing or doubling a payment.** The webhook endpoint saves each event id with a unique constraint, so the same event sent twice is ignored. The event record and the order update are saved in one transaction. If something crashes halfway, both are rolled back, so the retry is processed normally.

**Order status rules.** All the allowed moves are in one dictionary (`app/services/order_status.py`). An admin can only set shipped or delivered. Paid can only come from a verified payment, so nobody can mark an order as paid by hand.

## About the payment gateway

I wanted to use Razorpay, but its signup asked for a PAN number and I decided not to share it for a practice project. So I wrote a mock gateway (`app/services/mock_gateway.py`) that signs and checks payments with HMAC-SHA256, the same idea real gateways use.

There is an endpoint called `POST /payments/mock-pay` that pretends to be the checkout popup. It is only there for testing, and a real gateway would not have it. To switch to a real gateway later, the mock file would need to be replaced and that endpoint removed. The rest of the code would stay the same.

## Tech used

Python, FastAPI, PostgreSQL (I used Neon), SQLAlchemy 2, Alembic, Pydantic, PyJWT, bcrypt, pytest.

## Running it

You need Python 3.11 or newer and a PostgreSQL database.

```bash
git clone https://github.com/Mani12568/ecommerce-backend.git
cd ecommerce-backend
python -m venv venv
source venv/Scripts/activate     # on Mac/Linux: source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Fill in `.env`:

```
DATABASE_URL=postgresql+psycopg://user:password@host/dbname
JWT_SECRET_KEY=any long random string
PAYMENT_SECRET=another long random string
TEST_DATABASE_URL=postgresql+psycopg://user:password@host/dbname_test
```

You can make a random string with:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

Then create the tables and start the server:

```bash
alembic upgrade head
uvicorn app.main:app --reload
```

The docs are at http://127.0.0.1:8000/docs.

To make an admin, register a normal user first, then run this in your database:

```sql
UPDATE users SET role = 'ADMIN' WHERE email = 'you@example.com';
```

## Tests

```bash
pytest
```

The tests use their own database (`TEST_DATABASE_URL`) and wipe it before every test. The test setup refuses to run if that URL is the same as the real database, or if the database name doesn't contain "test". I added that after thinking about what would happen if I pasted the wrong URL.

The tests cover checkout, stock, cancelling, and the payment flow: valid and forged signatures, duplicate webhooks, failed payments and retries.

## Endpoints

| Area | Endpoints |
|---|---|
| Auth | `POST /auth/register`, `POST /auth/login`, `GET /users/me` |
| Browsing | `GET /categories`, `GET /products`, `GET /products/{id}` |
| Admin catalogue | `POST /categories`, `POST /products`, `PATCH /products/{id}`, `DELETE /products/{id}`, `POST /products/{id}/variants`, `PATCH /products/variants/{id}` |
| Cart | `GET /cart`, `POST /cart/items`, `PATCH /cart/items/{id}`, `DELETE /cart/items/{id}`, `DELETE /cart` |
| Orders | `POST /orders/checkout`, `GET /orders`, `GET /orders/{id}`, `POST /orders/{id}/cancel` |
| Admin orders | `GET /admin/orders`, `PATCH /admin/orders/{id}/status` |
| Payments | `POST /payments/orders/{id}/start`, `POST /payments/verify`, `POST /payments/webhook`, `POST /payments/mock-pay` (testing only) |

## Folder layout

```
app/
  core/       settings, password and token code, login checks
  db/         database connection
  models/     database tables
  schemas/    request and response shapes
  routers/    the endpoints
  services/   order and payment logic, mock gateway
alembic/      migrations
tests/        pytest tests
```

## Things I know are missing

- A paid order can't be cancelled, because that needs refunds and I haven't built them.
- If a customer never pays, their stock stays reserved until they cancel. I'd add a timer that releases it.
- No product images.
- Not deployed yet, and no Docker setup.