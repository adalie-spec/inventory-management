"""
Tests for restocking API endpoints (budget recommendations and submitted orders).
"""
from datetime import datetime


class TestRestockRecommendations:
    """Test suite for GET /api/restocking/recommendations."""

    def test_zero_budget_returns_no_items(self, client):
        """A zero budget recommends nothing."""
        response = client.get("/api/restocking/recommendations?budget=0")
        assert response.status_code == 200

        data = response.json()
        assert data["items"] == []
        assert data["total_cost"] == 0
        assert data["remaining_budget"] == 0

    def test_negative_budget_is_rejected(self, client):
        """A negative budget is a bad request."""
        response = client.get("/api/restocking/recommendations?budget=-1")
        assert response.status_code == 400
        assert "detail" in response.json()

    def test_recommendations_stay_within_budget(self, client):
        """Total cost never exceeds the budget, and totals add up."""
        for budget in (5000, 50000, 250000, 500000):
            data = client.get(f"/api/restocking/recommendations?budget={budget}").json()

            assert data["total_cost"] <= budget
            assert abs(data["total_cost"] + data["remaining_budget"] - budget) < 0.01
            line_sum = sum(item["line_total"] for item in data["items"])
            assert abs(line_sum - data["total_cost"]) < 0.01

    def test_recommendation_structure(self, client):
        """Each recommendation has the documented fields and valid values."""
        data = client.get("/api/restocking/recommendations?budget=500000").json()
        assert len(data["items"]) > 0

        for item in data["items"]:
            for field in ("sku", "name", "category", "warehouse", "trend",
                          "quantity_on_hand", "reorder_point", "forecasted_demand",
                          "deficit", "recommended_qty", "unit_cost", "line_total",
                          "lead_time_days", "urgent"):
                assert field in item
            assert item["deficit"] > 0
            assert 0 < item["recommended_qty"] <= item["deficit"]
            assert abs(item["line_total"] - item["recommended_qty"] * item["unit_cost"]) < 0.01

    def test_items_without_shortfall_are_excluded(self, client):
        """Items whose stock already covers the forecast are never recommended."""
        forecasts = {f["item_sku"]: f for f in client.get("/api/demand").json()}
        inventory = {i["sku"]: i for i in client.get("/api/inventory").json()}

        data = client.get("/api/restocking/recommendations?budget=500000").json()
        for item in data["items"]:
            assert forecasts[item["sku"]]["forecasted_demand"] > inventory[item["sku"]]["quantity_on_hand"]

    def test_urgent_items_come_first(self, client):
        """Urgent items are listed before non-urgent ones."""
        items = client.get("/api/restocking/recommendations?budget=500000").json()["items"]
        flags = [item["urgent"] for item in items]
        assert flags == sorted(flags, reverse=True)

    def test_larger_budget_never_recommends_less(self, client):
        """Raising the budget cannot lower the total spent."""
        small = client.get("/api/restocking/recommendations?budget=50000").json()
        large = client.get("/api/restocking/recommendations?budget=250000").json()
        assert large["total_cost"] >= small["total_cost"]


class TestRestockOrders:
    """Test suite for POST and GET /api/restocking/orders."""

    def _first_recommendation(self, client):
        data = client.get("/api/restocking/recommendations?budget=500000").json()
        return data["items"][0]

    def test_create_order(self, client):
        """A valid order is created with 201 and the expected fields."""
        rec = self._first_recommendation(client)
        payload = {"budget": 500000, "items": [{"sku": rec["sku"], "quantity": rec["recommended_qty"]}]}

        response = client.post("/api/restocking/orders", json=payload)
        assert response.status_code == 201

        order = response.json()
        assert order["order_type"] == "restock"
        assert order["status"] == "Processing"
        assert order["order_number"].startswith("ORD-")
        assert order["lead_time_days"] == rec["lead_time_days"]
        assert abs(order["total_value"] - rec["line_total"]) < 0.01

        order_date = datetime.fromisoformat(order["order_date"])
        expected = datetime.fromisoformat(order["expected_delivery"])
        assert (expected - order_date).days == order["lead_time_days"]

    def test_created_order_is_listed(self, client):
        """A created order appears in the restock list and in /api/orders."""
        rec = self._first_recommendation(client)
        payload = {"budget": 500000, "items": [{"sku": rec["sku"], "quantity": 1}]}
        created = client.post("/api/restocking/orders", json=payload).json()

        restock = client.get("/api/restocking/orders").json()
        assert created["id"] in [o["id"] for o in restock]
        assert all(o["order_type"] == "restock" for o in restock)

        all_orders = client.get("/api/orders").json()
        assert created["id"] in [o["id"] for o in all_orders]

        # The order is also reachable by id like any other order
        assert client.get(f"/api/orders/{created['id']}").status_code == 200

    def test_ids_are_unique_and_sequential(self, client):
        """Two orders get distinct ids and order numbers."""
        rec = self._first_recommendation(client)
        payload = {"budget": 500000, "items": [{"sku": rec["sku"], "quantity": 1}]}
        first = client.post("/api/restocking/orders", json=payload).json()
        second = client.post("/api/restocking/orders", json=payload).json()

        assert first["id"] != second["id"]
        assert first["order_number"] != second["order_number"]

    def test_prices_come_from_inventory(self, client):
        """The server prices lines from inventory; the client cannot set prices."""
        rec = self._first_recommendation(client)
        payload = {
            "budget": 500000,
            "items": [{"sku": rec["sku"], "quantity": 2, "unit_price": 0.01}],
        }
        order = client.post("/api/restocking/orders", json=payload).json()

        assert order["items"][0]["unit_price"] == rec["unit_cost"]
        assert abs(order["total_value"] - 2 * rec["unit_cost"]) < 0.01

    def test_lead_time_is_slowest_line(self, client):
        """The order lead time is the longest lead time among its lines."""
        items = client.get("/api/restocking/recommendations?budget=500000").json()["items"]
        lead_times = {i["lead_time_days"] for i in items}
        assert len(lead_times) > 1, "test data should span several lead times"

        payload = {"budget": 500000, "items": [{"sku": i["sku"], "quantity": 1} for i in items]}
        order = client.post("/api/restocking/orders", json=payload).json()
        assert order["lead_time_days"] == max(lead_times)

    def test_empty_order_is_rejected(self, client):
        """An order without items is a bad request."""
        response = client.post("/api/restocking/orders", json={"budget": 1000, "items": []})
        assert response.status_code == 400

    def test_unknown_sku_is_rejected(self, client):
        """An unknown SKU is a bad request."""
        payload = {"budget": 1000, "items": [{"sku": "NOPE-000", "quantity": 1}]}
        response = client.post("/api/restocking/orders", json=payload)
        assert response.status_code == 400
        assert "unknown sku" in response.json()["detail"].lower()

    def test_non_positive_quantity_is_rejected(self, client):
        """Zero or negative quantities are rejected."""
        rec = self._first_recommendation(client)
        for qty in (0, -5):
            payload = {"budget": 500000, "items": [{"sku": rec["sku"], "quantity": qty}]}
            assert client.post("/api/restocking/orders", json=payload).status_code == 400

    def test_duplicate_sku_is_rejected(self, client):
        """The same SKU twice in one order is rejected."""
        rec = self._first_recommendation(client)
        line = {"sku": rec["sku"], "quantity": 1}
        response = client.post("/api/restocking/orders", json={"budget": 500000, "items": [line, line]})
        assert response.status_code == 400

    def test_total_over_budget_is_rejected(self, client):
        """An order costing more than the stated budget is rejected."""
        rec = self._first_recommendation(client)
        payload = {"budget": 1, "items": [{"sku": rec["sku"], "quantity": 10}]}
        response = client.post("/api/restocking/orders", json=payload)
        assert response.status_code == 400
        assert "budget" in response.json()["detail"].lower()

    def test_rejected_order_is_not_stored(self, client):
        """A failed submission leaves the order list unchanged."""
        before = len(client.get("/api/orders").json())
        client.post("/api/restocking/orders", json={"budget": 1000, "items": []})
        assert len(client.get("/api/orders").json()) == before

    def test_orders_do_not_leak_between_tests(self, client):
        """The autouse fixture restores orders, so no restock order exists at test start."""
        assert client.get("/api/restocking/orders").json() == []


class TestRestockingHardening:
    """Edge cases found in review: non-finite budgets, absurd quantities, concurrent creation."""

    JSON_HEADERS = {"content-type": "application/json"}

    def test_recommendations_reject_non_finite_budget(self, client):
        """NaN and infinite budgets are a 400, not a server error."""
        for value in ("nan", "inf", "-inf", "1e400"):
            response = client.get(f"/api/restocking/recommendations?budget={value}")
            assert response.status_code == 400, value

    def test_post_rejects_non_finite_budget(self, client):
        """A NaN or Infinity budget must not bypass the total-vs-budget check."""
        before = len(client.get("/api/orders").json())
        for literal in ("NaN", "Infinity"):
            body = '{"budget": %s, "items": [{"sku": "MTR-304", "quantity": 1000}]}' % literal
            response = client.post("/api/restocking/orders", content=body, headers=self.JSON_HEADERS)
            assert response.status_code in (400, 422), literal
        assert len(client.get("/api/orders").json()) == before

    def test_excessive_quantity_is_rejected(self, client):
        """Quantities above the per-line cap, including int overflow, are a 400."""
        for qty in (1_000_001, 10 ** 400):
            body = '{"budget": 1e12, "items": [{"sku": "FLT-405", "quantity": %d}]}' % qty
            response = client.post("/api/restocking/orders", content=body, headers=self.JSON_HEADERS)
            assert response.status_code in (400, 422), qty

    def test_budget_equal_to_total_is_accepted(self, client):
        """An order costing exactly the budget is valid."""
        payload = {"budget": 18.99 * 3, "items": [{"sku": "PSU-501", "quantity": 3}]}
        response = client.post("/api/restocking/orders", json=payload)
        assert response.status_code == 201

    def test_concurrent_orders_get_unique_ids(self, client):
        """Parallel submissions never share an id or order number."""
        from concurrent.futures import ThreadPoolExecutor

        payload = {"budget": 500000, "items": [{"sku": "PSU-501", "quantity": 1}]}
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: client.post("/api/restocking/orders", json=payload), range(24)))

        assert all(r.status_code == 201 for r in results)
        ids = [r.json()["id"] for r in results]
        numbers = [r.json()["order_number"] for r in results]
        assert len(set(ids)) == len(ids)
        assert len(set(numbers)) == len(numbers)

    def test_partial_lines_cover_at_least_ten_percent(self, client):
        """A line is either fully covered or covers at least 10% of its shortfall."""
        for budget in range(1000, 500001, 7000):
            for item in client.get(f"/api/restocking/recommendations?budget={budget}").json()["items"]:
                assert item["recommended_qty"] * 10 >= item["deficit"] or item["recommended_qty"] == item["deficit"]

    def test_order_limit_is_enforced(self, client, monkeypatch):
        """Once the cap on stored restock orders is reached, new orders get 409 and are not stored."""
        import main

        monkeypatch.setattr(main, "MAX_RESTOCK_ORDERS", 2)
        payload = {"budget": 500000, "items": [{"sku": "PSU-501", "quantity": 1}]}
        assert client.post("/api/restocking/orders", json=payload).status_code == 201
        assert client.post("/api/restocking/orders", json=payload).status_code == 201

        response = client.post("/api/restocking/orders", json=payload)
        assert response.status_code == 409
        assert "limit" in response.json()["detail"].lower()
        assert len(client.get("/api/restocking/orders").json()) == 2

    def test_too_many_lines_is_rejected(self, client):
        """A body with more lines than the cap is refused by validation before any line is processed."""
        lines = [{"sku": "PSU-501", "quantity": 1}] * 101
        response = client.post("/api/restocking/orders", json={"budget": 500000, "items": lines})
        assert response.status_code == 422

    def test_oversized_sku_is_rejected_and_not_echoed(self, client):
        """An overlong SKU is refused (422) and the response does not repeat it."""
        long_sku = "X" * 10_000
        response = client.post(
            "/api/restocking/orders",
            json={"budget": 500000, "items": [{"sku": long_sku, "quantity": 1}]},
        )
        assert response.status_code == 422
        assert long_sku not in response.text


class TestRestockOrdersAndDashboard:
    """Restock orders are supplier purchases and must not change customer-order figures."""

    def test_restock_order_does_not_change_dashboard_summary(self, client):
        """pending_orders and total_orders_value are the same before and after a restock submission."""
        before = client.get("/api/dashboard/summary").json()

        payload = {"budget": 500000, "items": [{"sku": "PSU-501", "quantity": 10}]}
        assert client.post("/api/restocking/orders", json=payload).status_code == 201

        after = client.get("/api/dashboard/summary").json()
        assert after["pending_orders"] == before["pending_orders"]
        assert after["total_orders_value"] == before["total_orders_value"]
