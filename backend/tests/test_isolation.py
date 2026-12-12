"""Every user-owned resource must be invisible and immutable to other users.

Each test creates data as Alice, then substitutes Alice's resource IDs in Bob's
requests. Expected result: 404 (indistinguishable from "does not exist") and no
change to Alice's data.
"""

import io


def _alice_world(alice):
    tx = alice.add_tx(amount="500.00", description="Alice private", transaction_date="2026-10-03")
    cat = alice.post("/api/v1/categories", json={"name": "Alice only", "kind": "expense"}).json()
    budget = alice.post(
        "/api/v1/budgets", json={"month": "2026-10", "amount": "1000.00"}
    ).json()
    rule = alice.post(
        "/api/v1/recurring",
        json={"type": "expense", "amount": "50.00", "frequency": "monthly",
              "start_date": "2099-01-01", "category_id": alice.category_id("Subscriptions"),
              "description": "Alice sub"},
    ).json()
    csv = "date,amount,category,description\n2026-10-04,-10.00,Transport,Bus\n"
    preview = alice.post(
        "/api/v1/imports/preview", files={"file": ("a.csv", io.BytesIO(csv.encode()), "text/csv")}
    ).json()
    return {"tx": tx, "cat": cat, "budget": budget, "rule": rule, "import": preview}


def test_transactions_are_isolated(alice, bob):
    world = _alice_world(alice)
    tx_id = world["tx"]["id"]
    assert bob.get(f"/api/v1/transactions/{tx_id}").status_code == 404
    assert bob.patch(f"/api/v1/transactions/{tx_id}", json={"amount": "1.00"}).status_code == 404
    assert bob.delete(f"/api/v1/transactions/{tx_id}").status_code == 404
    assert bob.get("/api/v1/transactions").json()["total"] == 0
    assert alice.get(f"/api/v1/transactions/{tx_id}").json()["amount"] == "500.00"


def test_cannot_use_another_users_category(alice, bob):
    world = _alice_world(alice)
    r = bob.post(
        "/api/v1/transactions",
        json={"type": "expense", "amount": "5", "category_id": world["cat"]["id"],
              "transaction_date": "2026-10-01"},
    )
    assert r.status_code == 404
    assert bob.patch(f"/api/v1/categories/{world['cat']['id']}", json={"name": "Hacked"}
                     ).status_code == 404
    assert "Alice only" not in bob.categories()
    bob_tx = bob.add_tx()
    r = bob.patch(f"/api/v1/transactions/{bob_tx['id']}", json={"category_id": world["cat"]["id"]})
    assert r.status_code == 404
    r = bob.post("/api/v1/budgets", json={"month": "2026-10", "amount": "1",
                                           "category_id": world["cat"]["id"]})
    assert r.status_code == 404
    r = bob.post(
        "/api/v1/recurring",
        json={"type": "expense", "amount": "1", "frequency": "daily", "start_date": "2099-01-01",
              "category_id": world["cat"]["id"]},
    )
    assert r.status_code == 404


def test_budgets_are_isolated(alice, bob):
    world = _alice_world(alice)
    bid = world["budget"]["id"]
    assert bob.patch(f"/api/v1/budgets/{bid}", json={"amount": "1.00"}).status_code == 404
    assert bob.delete(f"/api/v1/budgets/{bid}").status_code == 404
    report = bob.get("/api/v1/budgets", params={"month": "2026-10"}).json()
    assert report["overall"] is None and report["categories"] == []
    copied = bob.post("/api/v1/budgets/copy", json={"from_month": "2026-10", "to_month": "2026-11"})
    assert copied.json()["overall"] is None


def test_recurring_rules_are_isolated(alice, bob):
    world = _alice_world(alice)
    rid = world["rule"]["id"]
    for method, url in (
        ("patch", f"/api/v1/recurring/{rid}"),
        ("post", f"/api/v1/recurring/{rid}/pause"),
        ("post", f"/api/v1/recurring/{rid}/cancel"),
        ("delete", f"/api/v1/recurring/{rid}"),
    ):
        kwargs = {"json": {"amount": "1.00"}} if method == "patch" else {}
        assert getattr(bob, method)(url, **kwargs).status_code == 404, url
    assert bob.get("/api/v1/recurring").json() == []
    assert bob.get("/api/v1/recurring/upcoming", params={"days": 366}).json() == []
    assert alice.get("/api/v1/recurring").json()[0]["status"] == "active"


def test_imports_are_isolated(alice, bob):
    world = _alice_world(alice)
    jid = world["import"]["id"]
    mapping = {"date_column": "date", "amount_column": "amount", "date_format": "YYYY-MM-DD",
               "category_column": "category"}
    assert bob.post(f"/api/v1/imports/{jid}/validate", json=mapping).status_code == 404
    assert bob.post(f"/api/v1/imports/{jid}/commit", json={}).status_code == 404
    assert bob.delete(f"/api/v1/imports/{jid}").status_code == 404
    assert bob.get("/api/v1/imports").json() == []


def test_reports_and_exports_only_include_own_data(alice, bob):
    _alice_world(alice)
    bob.add_tx(amount="7.00", description="Bob coffee", transaction_date="2026-10-03")
    params = {"start": "2026-10-01", "end": "2026-10-31"}
    summary = bob.get("/api/v1/reports/summary", params=params).json()
    assert summary["current"]["expense"] == "7.00"
    cats = bob.get("/api/v1/reports/categories", params=params).json()
    assert cats["total"] == "7.00"
    dash = bob.get("/api/v1/dashboard", params=params).json()
    assert [t["description"] for t in dash["recent_transactions"]] == ["Bob coffee"]
    export = bob.get("/api/v1/exports/transactions.csv").text
    assert "Bob coffee" in export and "Alice private" not in export
    summary_csv = bob.get("/api/v1/exports/monthly-summary.csv", params=params).text
    assert "500.00" not in summary_csv
    # Filtering by Alice's category id must not reveal her rows.
    alice_food = alice.category_id("Food and groceries")
    leaked = bob.get("/api/v1/transactions", params={"category_id": alice_food}).json()
    assert leaked["total"] == 0
    leaked_csv = bob.get("/api/v1/exports/transactions.csv", params={"category_id": alice_food})
    assert "Alice private" not in leaked_csv.text
