ADDRESS = {"shipping_address": "House 12, Ramnagar Road, Haldwani, Uttarakhand"}


def create_pending_order(client, headers, variant_id, quantity=1):
    added = client.post(
        "/cart/items",
        json={"variant_id": variant_id, "quantity": quantity},
        headers=headers,
    )
    assert added.status_code == 200, added.text
    order = client.post("/orders/checkout", json=ADDRESS, headers=headers)
    assert order.status_code == 201, order.text
    return order.json()


def start_payment(client, headers, order_id):
    response = client.post(f"/payments/orders/{order_id}/start", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["gateway_order_id"]


def mock_pay(client, headers, gateway_order_id, outcome="success"):
    response = client.post(
        "/payments/mock-pay",
        json={"gateway_order_id": gateway_order_id, "outcome": outcome},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()


def send_webhook(client, body, signature):
    return client.post(
        "/payments/webhook",
        content=body,
        headers={"X-Signature": signature, "Content-Type": "application/json"},
    )


def order_status(client, headers, order_id):
    return client.get(f"/orders/{order_id}", headers=headers).json()["status"]


def test_verified_payment_marks_order_paid(client, customer_headers, sample_product):
    variant_id = sample_product["variants"]["KUR-BLU-M"]
    order = create_pending_order(client, customer_headers, variant_id)
    gateway_order_id = start_payment(client, customer_headers, order["id"])
    paid = mock_pay(client, customer_headers, gateway_order_id)

    response = client.post(
        "/payments/verify",
        json={
            "gateway_order_id": gateway_order_id,
            "gateway_payment_id": paid["gateway_payment_id"],
            "signature": paid["signature"],
        },
        headers=customer_headers,
    )

    assert response.status_code == 200
    assert response.json()["order_status"] == "paid"
    assert response.json()["payment_status"] == "success"
    assert order_status(client, customer_headers, order["id"]) == "paid"


def test_forged_signature_is_rejected_and_order_stays_pending(
    client, customer_headers, sample_product
):
    variant_id = sample_product["variants"]["KUR-BLU-M"]
    order = create_pending_order(client, customer_headers, variant_id)
    gateway_order_id = start_payment(client, customer_headers, order["id"])
    paid = mock_pay(client, customer_headers, gateway_order_id)

    response = client.post(
        "/payments/verify",
        json={
            "gateway_order_id": gateway_order_id,
            "gateway_payment_id": paid["gateway_payment_id"],
            "signature": "0" * 64,
        },
        headers=customer_headers,
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid payment signature"
    assert order_status(client, customer_headers, order["id"]) == "pending"


def test_webhook_alone_can_mark_order_paid(client, customer_headers, sample_product):
    # the customer's browser never reports back, but the gateway's server does
    variant_id = sample_product["variants"]["KUR-BLU-M"]
    order = create_pending_order(client, customer_headers, variant_id)
    gateway_order_id = start_payment(client, customer_headers, order["id"])
    paid = mock_pay(client, customer_headers, gateway_order_id)

    response = send_webhook(
        client, paid["webhook_body"], paid["webhook_signature"]
    )

    assert response.status_code == 200
    assert response.json() == {"received": True, "duplicate": False}
    assert order_status(client, customer_headers, order["id"]) == "paid"


def test_duplicate_webhook_is_ignored(client, customer_headers, sample_product):
    variant_id = sample_product["variants"]["KUR-BLU-M"]
    order = create_pending_order(client, customer_headers, variant_id)
    gateway_order_id = start_payment(client, customer_headers, order["id"])
    paid = mock_pay(client, customer_headers, gateway_order_id)

    first = send_webhook(client, paid["webhook_body"], paid["webhook_signature"])
    second = send_webhook(client, paid["webhook_body"], paid["webhook_signature"])

    assert first.json()["duplicate"] is False
    assert second.status_code == 200
    assert second.json()["duplicate"] is True
    assert order_status(client, customer_headers, order["id"]) == "paid"


def test_forged_webhook_is_rejected(client, customer_headers, sample_product):
    variant_id = sample_product["variants"]["KUR-BLU-M"]
    order = create_pending_order(client, customer_headers, variant_id)
    gateway_order_id = start_payment(client, customer_headers, order["id"])

    fake_body = (
        '{"event_id":"evt_forged_1","event":"payment.captured",'
        f'"gateway_order_id":"{gateway_order_id}",'
        '"gateway_payment_id":"pay_forged_1"}'
    )
    response = send_webhook(client, fake_body, "0" * 64)

    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid webhook signature"
    assert order_status(client, customer_headers, order["id"]) == "pending"


def test_failed_payment_keeps_order_pending_and_retry_works(
    client, customer_headers, sample_product
):
    variant_id = sample_product["variants"]["KUR-BLU-M"]
    order = create_pending_order(client, customer_headers, variant_id)
    gateway_order_id = start_payment(client, customer_headers, order["id"])

    failed = mock_pay(client, customer_headers, gateway_order_id, outcome="failure")
    assert failed["signature"] is None
    send_webhook(client, failed["webhook_body"], failed["webhook_signature"])
    assert order_status(client, customer_headers, order["id"]) == "pending"

    # the customer tries again on the same order
    assert start_payment(client, customer_headers, order["id"]) == gateway_order_id
    paid = mock_pay(client, customer_headers, gateway_order_id)
    response = client.post(
        "/payments/verify",
        json={
            "gateway_order_id": gateway_order_id,
            "gateway_payment_id": paid["gateway_payment_id"],
            "signature": paid["signature"],
        },
        headers=customer_headers,
    )

    assert response.status_code == 200
    assert order_status(client, customer_headers, order["id"]) == "paid"


def test_paid_order_cannot_be_cancelled(client, customer_headers, sample_product):
    variant_id = sample_product["variants"]["KUR-BLU-M"]
    order = create_pending_order(client, customer_headers, variant_id)
    gateway_order_id = start_payment(client, customer_headers, order["id"])
    paid = mock_pay(client, customer_headers, gateway_order_id)
    send_webhook(client, paid["webhook_body"], paid["webhook_signature"])

    response = client.post(f"/orders/{order['id']}/cancel", headers=customer_headers)

    assert response.status_code == 409
    assert order_status(client, customer_headers, order["id"]) == "paid"


def test_admin_cannot_ship_unpaid_order_or_mark_it_paid(
    client, customer_headers, admin_headers, sample_product
):
    variant_id = sample_product["variants"]["KUR-BLU-M"]
    order = create_pending_order(client, customer_headers, variant_id)

    ship = client.patch(
        f"/admin/orders/{order['id']}/status",
        json={"status": "shipped"},
        headers=admin_headers,
    )
    assert ship.status_code == 409

    mark_paid = client.patch(
        f"/admin/orders/{order['id']}/status",
        json={"status": "paid"},
        headers=admin_headers,
    )
    assert mark_paid.status_code == 400
    assert order_status(client, customer_headers, order["id"]) == "pending"


def test_other_customer_cannot_verify_someone_elses_payment(
    client, customer_headers, make_user, sample_product
):
    variant_id = sample_product["variants"]["KUR-BLU-M"]
    order = create_pending_order(client, customer_headers, variant_id)
    gateway_order_id = start_payment(client, customer_headers, order["id"])
    paid = mock_pay(client, customer_headers, gateway_order_id)

    other_headers = make_user("other@example.com")
    response = client.post(
        "/payments/verify",
        json={
            "gateway_order_id": gateway_order_id,
            "gateway_payment_id": paid["gateway_payment_id"],
            "signature": paid["signature"],
        },
        headers=other_headers,
    )

    assert response.status_code == 404
    assert order_status(client, customer_headers, order["id"]) == "pending"