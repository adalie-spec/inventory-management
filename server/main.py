import math
import threading
from datetime import datetime, timedelta

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from typing import List, Optional
from pydantic import BaseModel, Field
from mock_data import inventory_items, orders, demand_forecasts, backlog_items, spending_summary, monthly_spending, category_spending, recent_transactions, purchase_orders

app = FastAPI(title="Factory Inventory Management System")

# Quarter mapping for date filtering
QUARTER_MAP = {
    'Q1-2025': ['2025-01', '2025-02', '2025-03'],
    'Q2-2025': ['2025-04', '2025-05', '2025-06'],
    'Q3-2025': ['2025-07', '2025-08', '2025-09'],
    'Q4-2025': ['2025-10', '2025-11', '2025-12']
}

def filter_by_month(items: list, month: Optional[str]) -> list:
    """Filter items by month/quarter based on order_date field"""
    if not month or month == 'all':
        return items

    if month.startswith('Q'):
        # Handle quarters
        if month in QUARTER_MAP:
            months = QUARTER_MAP[month]
            return [item for item in items if any(m in item.get('order_date', '') for m in months)]
    else:
        # Direct month match
        return [item for item in items if month in item.get('order_date', '')]

    return items

def apply_filters(items: list, warehouse: Optional[str] = None, category: Optional[str] = None,
                 status: Optional[str] = None) -> list:
    """Apply common filters to a list of items"""
    filtered = items

    if warehouse and warehouse != 'all':
        filtered = [item for item in filtered if item.get('warehouse') == warehouse]

    if category and category != 'all':
        filtered = [item for item in filtered if item.get('category', '').lower() == category.lower()]

    if status and status != 'all':
        filtered = [item for item in filtered if item.get('status', '').lower() == status.lower()]

    return filtered

# FastAPI's default 422 body repeats each rejected value under "input". For a field that failed because it
# was too long, that sends the whole oversized value back, so drop it and keep loc/msg/type.
@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    errors = [{k: v for k, v in err.items() if k not in ("input", "ctx", "url")} for err in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": errors})

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Data models
class InventoryItem(BaseModel):
    id: str
    sku: str
    name: str
    category: str
    warehouse: str
    quantity_on_hand: int
    reorder_point: int
    unit_cost: float
    location: str
    last_updated: str

class Order(BaseModel):
    id: str
    order_number: str
    customer: str
    items: List[dict]
    status: str
    order_date: str
    expected_delivery: str
    total_value: float
    actual_delivery: Optional[str] = None
    warehouse: Optional[str] = None
    category: Optional[str] = None
    # Set only on supplier restocking orders (order_type == "restock"); customer orders leave both unset
    order_type: Optional[str] = None
    lead_time_days: Optional[int] = None

class DemandForecast(BaseModel):
    id: str
    item_sku: str
    item_name: str
    current_demand: int
    forecasted_demand: int
    trend: str
    period: str

class BacklogItem(BaseModel):
    id: str
    order_id: str
    item_sku: str
    item_name: str
    quantity_needed: int
    quantity_available: int
    days_delayed: int
    priority: str
    has_purchase_order: Optional[bool] = False

class PurchaseOrder(BaseModel):
    id: str
    backlog_item_id: str
    supplier_name: str
    quantity: int
    unit_cost: float
    expected_delivery_date: str
    status: str
    created_date: str
    notes: Optional[str] = None

class CreatePurchaseOrderRequest(BaseModel):
    backlog_item_id: str
    supplier_name: str
    quantity: int
    unit_cost: float
    expected_delivery_date: str
    notes: Optional[str] = None

class RestockRecommendation(BaseModel):
    sku: str
    name: str
    category: str
    warehouse: str
    trend: str
    quantity_on_hand: int
    reorder_point: int
    forecasted_demand: int
    deficit: int
    recommended_qty: int
    unit_cost: float
    line_total: float
    lead_time_days: int
    urgent: bool

class RestockRecommendations(BaseModel):
    budget: float
    total_cost: float
    remaining_budget: float
    items: List[RestockRecommendation]

# Request size limits, defined before the models that use them
MAX_ORDER_LINES = 100
MAX_SKU_LENGTH = 32

class RestockOrderLine(BaseModel):
    # Real SKUs are short; the cap stops an oversized string from being parsed and echoed back
    sku: str = Field(max_length=MAX_SKU_LENGTH)
    quantity: int

class RestockOrderRequest(BaseModel):
    # Echoed by the client with the list it was shown; it only bounds this order's total and is not
    # an authoritative spending limit (the demo has no budget store to check it against)
    budget: float
    # Duplicate SKUs are rejected, so a valid order never has more lines than the catalog has items.
    # The cap is enforced by pydantic so an oversized body is refused before the handler loops over it.
    # An empty list is still rejected in the handler (400, not 422) to keep one error shape for bad orders.
    items: List[RestockOrderLine] = Field(max_length=MAX_ORDER_LINES)

# Supplier lead time per category, in days. Demo values: the data has no supplier lead time,
# so these are fixed assumptions rather than measured figures.
CATEGORY_LEAD_TIME_DAYS = {
    'sensors': 5,
    'circuit boards': 7,
    'power supplies': 10,
    'controllers': 12,
    'actuators': 14,
}
DEFAULT_LEAD_TIME_DAYS = 14

# Smallest share of an item's shortfall worth ordering when the budget cannot cover all of it (10%)
MIN_PARTIAL_PERCENT = 10

# Sanity cap on one order line. Prices come from inventory, but the budget in the request is
# client-supplied, so this is the only hard stop against absurd quantities.
MAX_LINE_QUANTITY = 1_000_000

# Orders live in memory with no persistence, so every accepted order stays until restart. The cap keeps
# a loop of valid POSTs from growing the list (and slowing every later request) without limit.
MAX_RESTOCK_ORDERS = 500

# Order ids are derived from max(existing) + 1; handlers run in a threadpool, so the read and the
# append must be one atomic step or two concurrent orders would get the same id.
order_creation_lock = threading.Lock()

def validate_budget(budget: float):
    # NaN and Infinity pass pydantic's float parsing and would defeat every comparison below
    if not math.isfinite(budget) or budget < 0:
        raise HTTPException(status_code=400, detail="Budget must be a finite, non-negative number")

def get_lead_time_days(category: str) -> int:
    return CATEGORY_LEAD_TIME_DAYS.get(category.lower(), DEFAULT_LEAD_TIME_DAYS)

# API endpoints
@app.get("/")
def root():
    return {"message": "Factory Inventory Management System API", "version": "1.0.0"}

@app.get("/api/inventory", response_model=List[InventoryItem])
def get_inventory(
    warehouse: Optional[str] = None,
    category: Optional[str] = None
):
    """Get all inventory items with optional filtering"""
    return apply_filters(inventory_items, warehouse, category)

@app.get("/api/inventory/{item_id}", response_model=InventoryItem)
def get_inventory_item(item_id: str):
    """Get a specific inventory item"""
    item = next((item for item in inventory_items if item["id"] == item_id), None)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    return item

@app.get("/api/orders", response_model=List[Order])
def get_orders(
    warehouse: Optional[str] = None,
    category: Optional[str] = None,
    status: Optional[str] = None,
    month: Optional[str] = None
):
    """Get all orders with optional filtering"""
    filtered_orders = apply_filters(orders, warehouse, category, status)
    filtered_orders = filter_by_month(filtered_orders, month)
    return filtered_orders

@app.get("/api/orders/{order_id}", response_model=Order)
def get_order(order_id: str):
    """Get a specific order"""
    order = next((order for order in orders if order["id"] == order_id), None)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return order

@app.get("/api/demand", response_model=List[DemandForecast])
def get_demand_forecasts():
    """Get demand forecasts"""
    return demand_forecasts

@app.get("/api/backlog", response_model=List[BacklogItem])
def get_backlog():
    """Get backlog items with purchase order status"""
    # Add has_purchase_order flag to each backlog item
    result = []
    for item in backlog_items:
        item_dict = dict(item)
        # Check if this backlog item has a purchase order
        has_po = any(po["backlog_item_id"] == item["id"] for po in purchase_orders)
        item_dict["has_purchase_order"] = has_po
        result.append(item_dict)
    return result

@app.get("/api/dashboard/summary")
def get_dashboard_summary(
    warehouse: Optional[str] = None,
    category: Optional[str] = None,
    status: Optional[str] = None,
    month: Optional[str] = None
):
    """Get summary statistics for dashboard with optional filtering"""
    # Filter inventory
    filtered_inventory = apply_filters(inventory_items, warehouse, category)

    # Filter orders. Supplier restocking orders are purchases, not customer orders: counting them would
    # inflate pending_orders and total_orders_value every time someone submits a restock.
    customer_orders = [o for o in orders if o.get("order_type") != "restock"]
    filtered_orders = apply_filters(customer_orders, warehouse, category, status)
    filtered_orders = filter_by_month(filtered_orders, month)

    total_inventory_value = sum(item["quantity_on_hand"] * item["unit_cost"] for item in filtered_inventory)
    low_stock_items = len([item for item in filtered_inventory if item["quantity_on_hand"] <= item["reorder_point"]])
    pending_orders = len([order for order in filtered_orders if order["status"] in ["Processing", "Backordered"]])
    total_backlog_items = len(backlog_items)

    return {
        "total_inventory_value": round(total_inventory_value, 2),
        "low_stock_items": low_stock_items,
        "pending_orders": pending_orders,
        "total_backlog_items": total_backlog_items,
        "total_orders_value": sum(order["total_value"] for order in filtered_orders)
    }

@app.get("/api/spending/summary")
def get_spending_summary():
    """Get spending summary statistics"""
    return spending_summary

@app.get("/api/spending/monthly")
def get_monthly_spending():
    """Get monthly spending breakdown"""
    return monthly_spending

@app.get("/api/spending/categories")
def get_category_spending():
    """Get spending by category"""
    return category_spending

@app.get("/api/spending/transactions")
def get_recent_transactions():
    """Get recent transactions"""
    return recent_transactions

@app.get("/api/reports/quarterly")
def get_quarterly_reports():
    """Get quarterly performance reports"""
    # Calculate quarterly statistics from orders
    quarters = {}

    for order in orders:
        order_date = order.get('order_date', '')
        # Determine quarter
        if '2025-01' in order_date or '2025-02' in order_date or '2025-03' in order_date:
            quarter = 'Q1-2025'
        elif '2025-04' in order_date or '2025-05' in order_date or '2025-06' in order_date:
            quarter = 'Q2-2025'
        elif '2025-07' in order_date or '2025-08' in order_date or '2025-09' in order_date:
            quarter = 'Q3-2025'
        elif '2025-10' in order_date or '2025-11' in order_date or '2025-12' in order_date:
            quarter = 'Q4-2025'
        else:
            continue

        if quarter not in quarters:
            quarters[quarter] = {
                'quarter': quarter,
                'total_orders': 0,
                'total_revenue': 0,
                'delivered_orders': 0,
                'avg_order_value': 0
            }

        quarters[quarter]['total_orders'] += 1
        quarters[quarter]['total_revenue'] += order.get('total_value', 0)
        if order.get('status') == 'Delivered':
            quarters[quarter]['delivered_orders'] += 1

    # Calculate averages and fulfillment rate
    result = []
    for q, data in quarters.items():
        if data['total_orders'] > 0:
            data['avg_order_value'] = round(data['total_revenue'] / data['total_orders'], 2)
            data['fulfillment_rate'] = round((data['delivered_orders'] / data['total_orders']) * 100, 1)
        result.append(data)

    # Sort by quarter
    result.sort(key=lambda x: x['quarter'])
    return result

@app.get("/api/reports/monthly-trends")
def get_monthly_trends():
    """Get month-over-month trends"""
    months = {}

    for order in orders:
        order_date = order.get('order_date', '')
        if not order_date:
            continue

        # Extract month (format: YYYY-MM-DD)
        month = order_date[:7]  # Gets YYYY-MM

        if month not in months:
            months[month] = {
                'month': month,
                'order_count': 0,
                'revenue': 0,
                'delivered_count': 0
            }

        months[month]['order_count'] += 1
        months[month]['revenue'] += order.get('total_value', 0)
        if order.get('status') == 'Delivered':
            months[month]['delivered_count'] += 1

    # Convert to list and sort
    result = list(months.values())
    result.sort(key=lambda x: x['month'])
    return result

def build_restock_recommendations(budget: float) -> dict:
    """Greedy budget fill over the demand forecast, most urgent items first."""
    inventory_by_sku = {item["sku"]: item for item in inventory_items}
    candidates = []

    for forecast in demand_forecasts:
        item = inventory_by_sku.get(forecast["item_sku"])
        if not item:
            continue  # No stock record, so no unit cost to budget with
        deficit = forecast["forecasted_demand"] - item["quantity_on_hand"]
        if deficit <= 0:
            continue
        candidates.append({
            "item": item,
            "forecast": forecast,
            "deficit": deficit,
            "urgent": item["quantity_on_hand"] < item["reorder_point"] or forecast["trend"] == "increasing",
        })

    # Urgent items claim the budget first, then the largest shortfall
    candidates.sort(key=lambda c: (not c["urgent"], -c["deficit"]))

    remaining = budget
    lines = []
    for c in candidates:
        item = c["item"]
        # Buy as much of the shortfall as the remaining budget allows; partial coverage is allowed
        qty = min(c["deficit"], math.floor(remaining / item["unit_cost"]))
        # Skip token orders: a partial line must cover at least 10% of the shortfall.
        # Integer ceiling division, to avoid float noise such as 70 * 0.1 = 7.000000000000001
        min_qty = max(1, -(-c["deficit"] * MIN_PARTIAL_PERCENT // 100))
        if qty < min_qty:
            continue
        line_total = round(qty * item["unit_cost"], 2)
        remaining -= line_total
        lines.append({
            "sku": item["sku"],
            "name": item["name"],
            "category": item["category"],
            "warehouse": item["warehouse"],
            "trend": c["forecast"]["trend"],
            "quantity_on_hand": item["quantity_on_hand"],
            "reorder_point": item["reorder_point"],
            "forecasted_demand": c["forecast"]["forecasted_demand"],
            "deficit": c["deficit"],
            "recommended_qty": qty,
            "unit_cost": item["unit_cost"],
            "line_total": line_total,
            "lead_time_days": get_lead_time_days(item["category"]),
            "urgent": c["urgent"],
        })

    total_cost = round(sum(line["line_total"] for line in lines), 2)
    return {
        "budget": budget,
        "total_cost": total_cost,
        "remaining_budget": round(budget - total_cost, 2),
        "items": lines,
    }

@app.get("/api/restocking/recommendations", response_model=RestockRecommendations)
def get_restock_recommendations(budget: float = 0):
    """Recommend items to restock from the demand forecast within a budget"""
    validate_budget(budget)
    return build_restock_recommendations(budget)

@app.get("/api/restocking/orders", response_model=List[Order])
def get_restock_orders():
    """Get submitted restocking orders, newest first. Not affected by the dashboard filters."""
    restock_orders = [o for o in orders if o.get("order_type") == "restock"]
    return sorted(restock_orders, key=lambda o: o["order_date"], reverse=True)

@app.post("/api/restocking/orders", response_model=Order, status_code=201)
def create_restock_order(request: RestockOrderRequest):
    """Submit a restocking order. Prices come from inventory, never from the client."""
    validate_budget(request.budget)
    if not request.items:
        raise HTTPException(status_code=400, detail="Order must contain at least one item")

    inventory_by_sku = {item["sku"]: item for item in inventory_items}
    order_items = []
    seen_skus = set()
    for line in request.items:
        item = inventory_by_sku.get(line.sku)
        if not item:
            raise HTTPException(status_code=400, detail=f"Unknown SKU {line.sku}")
        if line.sku in seen_skus:
            raise HTTPException(status_code=400, detail=f"Duplicate SKU {line.sku}")
        if line.quantity <= 0 or line.quantity > MAX_LINE_QUANTITY:
            raise HTTPException(
                status_code=400,
                detail=f"Quantity for {line.sku} must be between 1 and {MAX_LINE_QUANTITY}"
            )
        seen_skus.add(line.sku)
        order_items.append({
            "sku": item["sku"],
            "name": item["name"],
            "quantity": line.quantity,
            "unit_price": item["unit_cost"],
            "category": item["category"],
            "warehouse": item["warehouse"],
        })

    total_value = round(sum(i["quantity"] * i["unit_price"] for i in order_items), 2)
    if total_value > request.budget:
        raise HTTPException(
            status_code=400,
            detail=f"Order total {total_value} exceeds budget {request.budget}"
        )

    now = datetime.now()
    # The order arrives when its slowest line does
    lead_time_days = max(get_lead_time_days(i["category"]) for i in order_items)

    categories = {i["category"] for i in order_items}
    warehouses = {i["warehouse"] for i in order_items}

    new_order = {
        "id": "",  # assigned under the lock below
        "order_number": "",
        "customer": "Internal Restocking",
        "items": order_items,
        "status": "Processing",
        "order_date": now.strftime("%Y-%m-%dT%H:%M:%S"),
        "expected_delivery": (now + timedelta(days=lead_time_days)).strftime("%Y-%m-%dT%H:%M:%S"),
        "total_value": total_value,
        "actual_delivery": None,
        "warehouse": warehouses.pop() if len(warehouses) == 1 else "Multiple",
        "category": categories.pop() if len(categories) == 1 else "Multiple",
        "order_type": "restock",
        "lead_time_days": lead_time_days,
    }
    with order_creation_lock:
        # One pass over the list for the id, the order number and the cap check, instead of one pass each.
        # Continue the existing numbering: ids are sequential strings, order numbers are ORD-<year>-<NNNN>
        last_id = 0
        last_number = 0
        restock_count = 0
        for o in orders:
            last_id = max(last_id, int(o["id"]))
            last_number = max(last_number, int(o["order_number"].rsplit("-", 1)[1]))
            if o.get("order_type") == "restock":
                restock_count += 1
        if restock_count >= MAX_RESTOCK_ORDERS:
            raise HTTPException(
                status_code=409,
                detail=f"Restock order limit reached ({MAX_RESTOCK_ORDERS}); restart the demo server to reset"
            )
        new_order["id"] = str(last_id + 1)
        new_order["order_number"] = f"ORD-{now.year}-{last_number + 1:04d}"
        # Append in place: mock_data and main share this list object
        orders.append(new_order)
    return new_order

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
