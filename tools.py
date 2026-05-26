import json
import random
import uuid
from datetime import datetime


with open("data/orders.json")        as f: ORDERS         = json.load(f)["orders"]
with open("data/crm_cases.json")     as f: crm_data       = json.load(f)
with open("data/kb_articles.json")   as f: KB_ARTICLES    = json.load(f)["articles"]
with open("data/payment_config.json")as f: PAYMENT_CONFIG = json.load(f)

CUSTOMERS = crm_data["customers"]
CASES     = crm_data["cases"]



def get_order(order_id: str) -> dict:
    """Fetch order status and tracking details by order ID."""
    order = next((o for o in ORDERS if o["order_id"] == order_id), None)
    if not order:
        return {"error": f"Order {order_id} not found"}
    return order


def cancel_order_item(order_id: str, line_id: int) -> dict:
    """Cancel a specific line item in an order."""
    order = next((o for o in ORDERS if o["order_id"] == order_id), None)
    if not order:
        return {"error": f"Order {order_id} not found"}

    if order["status"] not in ["placed", "processing"]:
        return {
            "error": f"Cannot cancel items on an order with status '{order['status']}'. Cancellation is only allowed for orders in 'placed' or 'processing' status."
        }

    item = next((i for i in order["items"] if i["line_id"] == line_id), None)
    if not item:
        return {"error": f"Line item {line_id} not found in order {order_id}"}
    if item["status"] == "cancelled":
        return {"error": f"Line item {line_id} is already cancelled"}

    item["status"] = "cancelled"
    refund_amount = item["unit_price"] * item["quantity"]
    return {
        "success": True,
        "cancelled_item": item["name"],
        "refund_amount": refund_amount,
        "message": f"Item '{item['name']}' cancelled. Refund of Rs.{refund_amount} will be processed."
    }


def update_shipping_address(order_id: str, new_address: dict) -> dict:
    """Update the shipping address for an order."""
    order = next((o for o in ORDERS if o["order_id"] == order_id), None)
    if not order:
        return {"error": f"Order {order_id} not found"}
    if order["status"] == "delivered":
        return {"error": "Cannot update address for a delivered order"}

    order["shipping_address"] = new_address
    return {
        "success": True,
        "message": f"Shipping address updated for order {order_id}",
        "new_address": new_address
    }



def initiate_refund(order_id: str, amount: float, payment_method: str) -> dict:
    """Initiate a refund. Will raise an error if amount exceeds Rs.25,000."""
    limit = PAYMENT_CONFIG["auto_refund_limit_inr"]

    if amount > limit:
        return {
            "error": "REFUND_EXCEEDS_THRESHOLD",
            "message": f"Refund of Rs.{amount} exceeds the auto-refund limit of Rs.{limit}. Must be escalated to a specialist."
        }

    max_retries = 3
    for attempt in range(1, max_retries + 1):
        # Simulate occasional gateway failure
        if random.random() < PAYMENT_CONFIG["behaviour"]["failure_rate"]:
            if attempt < max_retries:
                print(f"[Payments] Gateway timeout on attempt {attempt}, retrying...")
                continue
            else:
                return {
                    "error": PAYMENT_CONFIG["behaviour"]["failure_message"],
                    "message": f"Payment gateway timeout after {max_retries} attempts. Please retry later."
                }

        # Success
        return {
            "success": True,
            "refund_id": f"REF-{uuid.uuid4().hex[:8].upper()}",
            "amount": amount,
            "payment_method": payment_method,
            "sla_days": PAYMENT_CONFIG["refund_sla_days"],
            "attempt": attempt,
            "message": f"Refund of Rs.{amount} initiated to {payment_method}. Will reflect in {PAYMENT_CONFIG['refund_sla_days']} business days."
        }

# ── CRM Tools ─────────────────────────────────────────────────────────────────

def get_customer(customer_id: str) -> dict:
    """Fetch customer profile by customer ID."""
    customer = next((c for c in CUSTOMERS if c["customer_id"] == customer_id), None)
    if not customer:
        return {"error": f"Customer {customer_id} not found"}
    return customer


def create_crm_case(customer_id: str, order_id: str, description: str,
                    amount_inr: float, trace_id: str, priority: str = "high") -> dict:
    """Create a new escalation case in the CRM."""
    case_id = f"CASE-{uuid.uuid4().hex[:6].upper()}"
    new_case = {
        "case_id":     case_id,
        "customer_id": customer_id,
        "order_id":    order_id,
        "status":      "open",
        "priority":    priority,
        "description": description,
        "amount_inr":  amount_inr,
        "trace_id":    trace_id,
        "created_at":  datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    }
    CASES.append(new_case)
    return {
        "success": True,
        "case_id": case_id,
        "message": f"Escalation case {case_id} created. A specialist will respond within 24 hours."
    }


# ── KB Tools ──────────────────────────────────────────────────────────────────

def search_kb(tags: list[str]) -> dict:
    """Search knowledge base articles by tags."""
    matched = [
        a for a in KB_ARTICLES
        if any(tag in a["tags"] for tag in tags)
    ]
    if not matched:
        return {"error": "No articles found for the given tags"}
    return {"articles": matched}