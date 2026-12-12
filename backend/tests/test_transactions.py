from decimal import Decimal


def test_create_read_update_delete(alice):
    created = alice.add_tx(amount="1250.50", description="Market", payee="Magnum", notes="weekly")
    assert created["amount"] == "1250.50"
    assert created["currency"] == "KZT"
    assert created["category"]["name"] == "Food and groceries"
    tx_id = created["id"]

    got = alice.get(f"/api/v1/transactions/{tx_id}")
    assert got.status_code == 200 and got.json()["payee"] == "Magnum"

    updated = alice.patch(f"/api/v1/transactions/{tx_id}", json={"amount": "99.99", "notes": ""})
    assert updated.status_code == 200
    assert updated.json()["amount"] == "99.99"
    assert updated.json()["notes"] is None

    assert alice.delete(f"/api/v1/transactions/{tx_id}").status_code == 204
    assert alice.get(f"/api/v1/transactions/{tx_id}").status_code == 404


def test_amount_validation(alice):
    food = alice.category_id("Food and groceries")
    base = {"type": "expense", "category_id": food, "transaction_date": "2026-10-01"}
    for bad in ("0", "-5.00", "10.005", "abc", "100000000000000"):
        r = alice.post("/api/v1/transactions", json={**base, "amount": bad})
        assert r.status_code == 422, bad
    assert alice.post("/api/v1/transactions", json={**base, "amount": "0.01"}).status_code == 201


def test_category_type_must_match(alice):
    salary = alice.category_id("Salary")
    r = alice.post(
        "/api/v1/transactions",
        json={"type": "expense", "amount": "5", "category_id": salary,
              "transaction_date": "2026-10-01"},
    )
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "category_type_mismatch"
    tx = alice.add_tx()
    r = alice.patch(f"/api/v1/transactions/{tx['id']}", json={"type": "income"})
    assert r.status_code == 400  # food category is not an income category
    r = alice.patch(
        f"/api/v1/transactions/{tx['id']}", json={"type": "income", "category_id": salary}
    )
    assert r.status_code == 200 and r.json()["type"] == "income"


def test_inactive_category_rules(alice):
    tx = alice.add_tx()
    shopping = alice.category_id("Shopping")
    food = alice.category_id("Food and groceries")
    alice.patch(f"/api/v1/categories/{food}", json={"is_active": False})
    # Historical transaction keeps its category and can still be edited.
    r = alice.patch(f"/api/v1/transactions/{tx['id']}", json={"amount": "50.00"})
    assert r.status_code == 200
    assert r.json()["category"]["name"] == "Food and groceries"
    assert r.json()["category"]["is_active"] is False
    # But it cannot be assigned to new transactions.
    r = alice.post(
        "/api/v1/transactions",
        json={"type": "expense", "amount": "5", "category_id": food,
              "transaction_date": "2026-10-01"},
    )
    assert r.json()["error"]["code"] == "category_inactive"
    # Moving away and back to the inactive category is refused.
    alice.patch(f"/api/v1/transactions/{tx['id']}", json={"category_id": shopping})
    r = alice.patch(f"/api/v1/transactions/{tx['id']}", json={"category_id": food})
    assert r.status_code == 400


def test_foreign_currency_rejected(alice):
    r = alice.post(
        "/api/v1/transactions",
        json={"type": "expense", "amount": "5", "currency": "USD",
              "category_id": alice.category_id("Transport"), "transaction_date": "2026-10-01"},
    )
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "currency_not_supported"


def test_filters_search_sort_and_pagination(alice):
    transport = alice.category_id("Transport")
    alice.add_tx(amount="10.00", transaction_date="2026-09-30", description="Bus ticket",
                 category_id=transport)
    alice.add_tx(amount="20.00", transaction_date="2026-10-01", description="Groceries 50%")
    alice.add_tx(amount="30.00", transaction_date="2026-10-31", payee="Taxi Co",
                 category_id=transport)
    alice.add_tx(type="income", amount="1000.00", transaction_date="2026-10-05")

    def q(**params):
        r = alice.get("/api/v1/transactions", params=params)
        assert r.status_code == 200, r.text
        return r.json()

    october = q(start="2026-10-01", end="2026-10-31")
    assert october["total"] == 3
    assert q(type="income")["total"] == 1
    assert q(category_id=transport)["total"] == 2
    assert q(min_amount="15", max_amount="30")["total"] == 2
    assert q(search="taxi")["items"][0]["payee"] == "Taxi Co"
    assert q(search="50%")["total"] == 1  # LIKE wildcards are escaped
    assert q(search="%")["total"] == 1
    by_amount = q(sort="amount", order="asc")["items"]
    assert [i["amount"] for i in by_amount] == ["10.00", "20.00", "30.00", "1000.00"]
    page = q(page=2, page_size=3)
    assert page["total"] == 4 and len(page["items"]) == 1
    bad = alice.get("/api/v1/transactions", params={"start": "2026-10-31", "end": "2026-10-01"})
    assert bad.status_code == 400


def test_monetary_precision_end_to_end(alice):
    for _ in range(10):
        alice.add_tx(amount="0.10", transaction_date="2026-10-02")
    alice.add_tx(amount="0.20", transaction_date="2026-10-02")
    summary = alice.get(
        "/api/v1/reports/summary", params={"start": "2026-10-01", "end": "2026-10-31"}
    ).json()
    assert summary["current"]["expense"] == "1.20"
    assert Decimal(summary["current"]["net"]) == Decimal("-1.20")


def test_category_management(alice):
    created = alice.post("/api/v1/categories", json={"name": "Pets", "kind": "expense",
                                                      "color": "#aa00ff"})
    assert created.status_code == 201
    cid = created.json()["id"]
    assert alice.post("/api/v1/categories", json={"name": "pets", "kind": "expense"}
                      ).status_code == 409
    # Same name is fine for the other kind.
    assert alice.post("/api/v1/categories", json={"name": "Pets", "kind": "income"}
                      ).status_code == 201
    assert alice.patch(f"/api/v1/categories/{cid}", json={"color": "red"}).status_code == 422
    renamed = alice.patch(f"/api/v1/categories/{cid}", json={"name": "Pet care"})
    assert renamed.json()["name"] == "Pet care"
    off = alice.patch(f"/api/v1/categories/{cid}", json={"is_active": False}).json()
    assert off["is_active"] is False
    active = alice.get("/api/v1/categories", params={"include_inactive": False}).json()
    assert cid not in {c["id"] for c in active}
