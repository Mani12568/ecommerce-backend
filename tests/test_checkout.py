ADDRESS = {"shipping_address": "House 12, Ramnagar Road, Haldwani, Uttarakhand"}


def add_to_cart(client, headers, variant_id, quantity=1):
    response = client.post(
        "/cart/items",
        json={"variant_id": variant_id, "quantity": quantity},
        headers=headers,
    )
    assert response.status_code == 200, response.text


def get_stock(client, product_id, variant_id):
    product = client.get(f"/products/{product_id}").json()
    return next(v["stock"] for v in product["variants"] if v["id"] == variant_id)


def test_checkout_reserves_stock_and_empties_cart(
    client, customer_headers, sample_product
):
    variant_id = sample_product["variants"]["KUR-BLU-M"]
    add_to_cart(client, customer_headers, variant_id, quantity=2)

    response = client.post("/orders/checkout", json=ADDRESS, headers=customer_headers)

    assert response.status_code == 201
    order = response.json()
    assert order["status"] == "pending"
    assert order["total_amount"] == "1598.00"
    assert get_stock(client, sample_product["product_id"], variant_id) == 3

    cart = client.get("/cart", headers=customer_headers).json()
    assert cart["items"] == []


def test_order_keeps_the_price_it_was_placed_at(
    client, customer_headers, admin_headers, sample_product
):
    variant_id = sample_product["variants"]["KUR-BLU-M"]
    add_to_cart(client, customer_headers, variant_id)
    order = client.post(
        "/orders/checkout", json=ADDRESS, headers=customer_headers
    ).json()

    change = client.patch(
        f"/products/{sample_product['product_id']}",
        json={"price": "999.00"},
        headers=admin_headers,
    )
    assert change.status_code == 200

    saved = client.get(f"/orders/{order['id']}", headers=customer_headers).json()
    assert saved["total_amount"] == "799.00"
    assert saved["items"][0]["unit_price"] == "799.00"


def test_checkout_with_empty_cart_is_rejected(client, customer_headers):
    response = client.post("/orders/checkout", json=ADDRESS, headers=customer_headers)
    assert response.status_code == 400
    assert response.json()["detail"] == "Your cart is empty"


def test_checkout_refused_when_stock_ran_out(
    client, customer_headers, admin_headers, sample_product
):
    variant_id = sample_product["variants"]["KUR-BLU-L"]
    add_to_cart(client, customer_headers, variant_id)

    # the shop sells the last one before this customer checks out
    client.patch(
        f"/products/variants/{variant_id}",
        json={"stock": 0},
        headers=admin_headers,
    )

    response = client.post("/orders/checkout", json=ADDRESS, headers=customer_headers)

    assert response.status_code == 409
    assert "only 0 left" in response.json()["detail"]
    assert get_stock(client, sample_product["product_id"], variant_id) == 0
    cart = client.get("/cart", headers=customer_headers).json()
    assert len(cart["items"]) == 1


def test_cancel_returns_stock_and_cannot_be_repeated(
    client, customer_headers, sample_product
):
    variant_id = sample_product["variants"]["KUR-BLU-M"]
    add_to_cart(client, customer_headers, variant_id, quantity=2)
    order = client.post(
        "/orders/checkout", json=ADDRESS, headers=customer_headers
    ).json()
    assert get_stock(client, sample_product["product_id"], variant_id) == 3

    cancelled = client.post(f"/orders/{order['id']}/cancel", headers=customer_headers)
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert get_stock(client, sample_product["product_id"], variant_id) == 5

    again = client.post(f"/orders/{order['id']}/cancel", headers=customer_headers)
    assert again.status_code == 409
    assert get_stock(client, sample_product["product_id"], variant_id) == 5


def test_customer_cannot_see_another_customers_order(
    client, customer_headers, make_user, sample_product
):
    variant_id = sample_product["variants"]["KUR-BLU-M"]
    add_to_cart(client, customer_headers, variant_id)
    order = client.post(
        "/orders/checkout", json=ADDRESS, headers=customer_headers
    ).json()

    other_headers = make_user("other@example.com")
    response = client.get(f"/orders/{order['id']}", headers=other_headers)
    assert response.status_code == 404