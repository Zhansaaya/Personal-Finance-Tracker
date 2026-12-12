from datetime import date


def _summary(api, start, end):
    r = api.get("/api/v1/reports/summary", params={"start": start, "end": end})
    assert r.status_code == 200, r.text
    return r.json()


def test_month_boundaries_are_inclusive(alice):
    alice.add_tx(amount="1.00", transaction_date="2026-09-30")
    alice.add_tx(amount="2.00", transaction_date="2026-10-01")
    alice.add_tx(amount="4.00", transaction_date="2026-10-31")
    alice.add_tx(amount="8.00", transaction_date="2026-11-01")
    oct_ = _summary(alice, "2026-10-01", "2026-10-31")
    assert oct_["current"]["expense"] == "6.00"
    assert oct_["previous_period"] == {"start": "2026-09-01", "end": "2026-09-30", "days": 30}
    assert oct_["previous"]["expense"] == "1.00"
    assert oct_["expense_change"]["absolute"] == "5.00"
    assert oct_["expense_change"]["percent"] == "500.0"


def test_year_boundary_and_leap_february(alice):
    alice.add_tx(amount="10.00", transaction_date="2027-12-31")
    alice.add_tx(amount="20.00", transaction_date="2028-01-01")
    alice.add_tx(amount="30.00", transaction_date="2028-02-29")
    jan = _summary(alice, "2028-01-01", "2028-01-31")
    assert jan["current"]["expense"] == "20.00"
    assert jan["previous"]["expense"] == "10.00"
    feb = _summary(alice, "2028-02-01", "2028-02-29")
    assert feb["current"]["expense"] == "30.00"
    assert feb["period"]["days"] == 29


def test_empty_period_and_zero_previous(alice):
    empty = _summary(alice, "2026-10-01", "2026-10-31")
    assert empty["current"] == {"income": "0.00", "expense": "0.00", "net": "0.00",
                                "transaction_count": 0}
    assert empty["previous_has_data"] is False
    assert empty["expense_change"]["percent"] is None
    alice.add_tx(amount="50.00", transaction_date="2026-10-10")
    first = _summary(alice, "2026-10-01", "2026-10-31")
    assert first["expense_change"]["percent"] is None  # previous period was zero
    assert first["expense_change"]["direction"] == "up"


def test_net_cash_flow_and_income_not_counted_as_expense(alice):
    alice.add_tx(type="income", amount="1000.00", transaction_date="2026-10-05")
    alice.add_tx(amount="250.25", transaction_date="2026-10-06")
    s = _summary(alice, "2026-10-01", "2026-10-31")
    assert s["current"]["income"] == "1000.00"
    assert s["current"]["expense"] == "250.25"
    assert s["current"]["net"] == "749.75"


def test_edits_and_deletes_update_reports_and_budgets(alice):
    food = alice.category_id("Food and groceries")
    alice.post("/api/v1/budgets", json={"month": "2026-10", "amount": "100.00",
                                         "category_id": food})
    tx = alice.add_tx(amount="70.00", transaction_date="2026-10-10")

    def food_budget():
        report = alice.get("/api/v1/budgets", params={"month": "2026-10"}).json()
        return report["categories"][0]

    assert food_budget()["spent"] == "70.00"
    assert food_budget()["status"] == "within"
    alice.patch(f"/api/v1/transactions/{tx['id']}", json={"amount": "85.00"})
    assert food_budget()["status"] == "nearing"
    assert food_budget()["percent_used"] == "85.0"
    alice.patch(f"/api/v1/transactions/{tx['id']}", json={"amount": "120.00"})
    assert food_budget()["status"] == "exceeded"
    assert food_budget()["remaining"] == "-20.00"
    # Moving the transaction to another month removes it from October.
    alice.patch(f"/api/v1/transactions/{tx['id']}", json={"transaction_date": "2026-11-01"})
    assert food_budget()["spent"] == "0.00"
    alice.patch(f"/api/v1/transactions/{tx['id']}", json={"transaction_date": "2026-10-31"})
    assert food_budget()["spent"] == "120.00"
    alice.delete(f"/api/v1/transactions/{tx['id']}")
    assert food_budget()["spent"] == "0.00"
    assert _summary(alice, "2026-10-01", "2026-10-31")["current"]["expense"] == "0.00"


def test_overall_and_category_budgets(alice):
    food = alice.category_id("Food and groceries")
    transport = alice.category_id("Transport")
    alice.post("/api/v1/budgets", json={"month": "2026-10", "amount": "300.00"})
    alice.post("/api/v1/budgets", json={"month": "2026-10", "amount": "100.00",
                                         "category_id": food, "warn_threshold_pct": 50})
    dup = alice.post("/api/v1/budgets", json={"month": "2026-10", "amount": "5.00",
                                               "category_id": food})
    assert dup.status_code == 409
    dup_overall = alice.post("/api/v1/budgets", json={"month": "2026-10", "amount": "5.00"})
    assert dup_overall.status_code == 409
    salary = alice.category_id("Salary")
    bad = alice.post("/api/v1/budgets", json={"month": "2026-10", "amount": "5",
                                               "category_id": salary})
    assert bad.status_code == 400
    alice.add_tx(amount="60.00", transaction_date="2026-10-02", category_id=food)
    alice.add_tx(amount="40.00", transaction_date="2026-10-02", category_id=transport)
    alice.add_tx(type="income", amount="5000.00", transaction_date="2026-10-02")
    report = alice.get("/api/v1/reports/budget", params={"month": "2026-10"}).json()
    assert report["overall"]["spent"] == "100.00"  # income excluded
    assert report["overall"]["status"] == "within"
    assert report["categories"][0]["status"] == "nearing"  # 60% >= 50% threshold
    assert report["unbudgeted_spending"] == "40.00"
    assert report["total_spent"] == "100.00"


def test_zero_budget_and_copy(alice):
    food = alice.category_id("Food and groceries")
    zero = alice.post("/api/v1/budgets", json={"month": "2026-10", "amount": "0.00",
                                                "category_id": food}).json()
    assert zero["percent_used"] is None and zero["status"] == "within"
    alice.add_tx(amount="1.00", transaction_date="2026-10-02")
    report = alice.get("/api/v1/budgets", params={"month": "2026-10"}).json()
    assert report["categories"][0]["status"] == "exceeded"
    copied = alice.post("/api/v1/budgets/copy",
                        json={"from_month": "2026-10", "to_month": "2026-11"}).json()
    assert copied["categories"][0]["amount"] == "0.00"
    again = alice.post("/api/v1/budgets/copy",
                       json={"from_month": "2026-10", "to_month": "2026-11"}).json()
    assert len(again["categories"]) == 1  # not duplicated
    assert alice.get("/api/v1/budgets", params={"month": "2026-13"}).status_code == 422


def test_category_breakdown_and_cashflow(alice):
    food = alice.category_id("Food and groceries")
    transport = alice.category_id("Transport")
    alice.add_tx(amount="75.00", transaction_date="2026-10-01", category_id=food)
    alice.add_tx(amount="25.00", transaction_date="2026-10-20", category_id=transport)
    alice.add_tx(type="income", amount="300.00", transaction_date="2026-09-15")
    params = {"start": "2026-10-01", "end": "2026-10-31"}
    cats = alice.get("/api/v1/reports/categories", params=params).json()
    assert [(i["category"]["name"], i["share_percent"]) for i in cats["items"]] == [
        ("Food and groceries", "75.0"),
        ("Transport", "25.0"),
    ]
    flow = alice.get("/api/v1/reports/cashflow",
                     params={"start": "2026-08-01", "end": "2026-10-31", "granularity": "month"})
    points = flow.json()["points"]
    assert [p["start"] for p in points] == ["2026-08-01", "2026-09-01", "2026-10-01"]
    assert points[0] == {"start": "2026-08-01", "end": "2026-08-31", "income": "0.00",
                         "expense": "0.00", "net": "0.00"}
    assert points[1]["net"] == "300.00"
    assert points[2]["net"] == "-100.00"
    weekly = alice.get("/api/v1/reports/cashflow", params={**params, "granularity": "week"})
    assert sum(float(p["expense"]) for p in weekly.json()["points"]) == 100.0


def test_comparison_handles_missing_categories_and_lengths(alice):
    food = alice.category_id("Food and groceries")
    transport = alice.category_id("Transport")
    alice.add_tx(amount="100.00", transaction_date="2026-09-10", category_id=food)
    alice.add_tx(amount="150.00", transaction_date="2026-10-10", category_id=food)
    alice.add_tx(amount="30.00", transaction_date="2026-10-11", category_id=transport)
    r = alice.get("/api/v1/reports/compare", params={
        "a_start": "2026-09-01", "a_end": "2026-09-30",
        "b_start": "2026-10-01", "b_end": "2026-10-31",
    })
    data = r.json()
    assert data["expense_change"]["absolute"] == "80.00"
    assert data["expense_change"]["percent"] == "80.0"
    assert data["different_lengths"] is True
    assert data["average_daily_expense_a"] == "3.33"
    assert data["average_daily_expense_b"] == "5.81"
    by_name = {c["category"]["name"]: c for c in data["categories"]}
    assert by_name["Transport"]["only_in"] == "b"
    assert by_name["Transport"]["change"]["percent"] is None
    assert by_name["Food and groceries"]["change"]["percent"] == "50.0"
    assert data["budget_a"] is not None  # full months include budget utilisation
    empty = alice.get("/api/v1/reports/compare", params={
        "a_start": "2025-01-01", "a_end": "2025-01-31",
        "b_start": "2026-10-01", "b_end": "2026-10-31",
    }).json()
    assert any("no transactions" in n for n in empty["notes"])


def test_default_period_is_current_month_in_user_timezone(alice):
    from app.services.periods import current_month

    expected = current_month("Asia/Almaty")
    dash = alice.get("/api/v1/dashboard").json()
    assert dash["summary"]["period"]["start"] == expected.start.isoformat()
    assert dash["summary"]["period"]["end"] == expected.end.isoformat()
    assert dash["has_any_transactions"] is False
    assert dash["top_expense_categories"] == []
    assert alice.get("/api/v1/reports/summary", params={"start": "2026-10-01"}).status_code == 400


def test_dashboard_with_data(alice):
    today = date.today().isoformat()
    alice.add_tx(amount="12.00", transaction_date=today, description="Lunch")
    dash = alice.get("/api/v1/dashboard", params={"start": "2000-01-01", "end": "2099-12-31"})
    assert dash.status_code == 400  # longer than the reporting limit
    dash = alice.get("/api/v1/dashboard").json()
    assert dash["has_any_transactions"] is True
    assert dash["recent_transactions"][0]["description"] == "Lunch"
