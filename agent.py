import os
import uuid
import time
import json
from openai import OpenAI
from dotenv import load_dotenv
from tools import (
    get_order, cancel_order_item, update_shipping_address,
    initiate_refund, get_customer, create_crm_case, search_kb
)
import httpx
import re

load_dotenv()

client = OpenAI(
    api_key=os.getenv("groq_api_key"),
    base_url="https://api.groq.com/openai/v1",
    http_client=httpx.Client(verify=False)
)

SESSION_STORE = {}

# ── Tool definitions (tells Groq what tools exist) ─────────────────────────

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_order",
            "description": "Fetch order status, tracking number, items, and shipping address by order ID.",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {"type": "string", "description": "The order ID e.g. ORD-78321"}
                },
                "required": ["order_id"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "cancel_order_item",
            "description": "Cancel a specific line item in an order by its line_id.",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {"type": "string"},
                    "line_id":  {"type": "integer", "description": "The line item number to cancel (1-indexed)"}
                },
                "required": ["order_id", "line_id"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "update_shipping_address",
            "description": "Update the shipping address for an order.",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {"type": "string"},
                    "new_address": {
                        "type": "object",
                        "properties": {
                            "line1":   {"type": "string"},
                            "city":    {"type": "string"},
                            "state":   {"type": "string"},
                            "pincode": {"type": "string"}
                        },
                        "required": ["line1", "city", "state", "pincode"]
                    }
                },
                "required": ["order_id", "new_address"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "initiate_refund",
            "description": "Initiate a refund for an order. Only use for amounts up to Rs.25000. Never call this if amount exceeds Rs.25000.",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id":       {"type": "string"},
                    "amount":         {"type": "number", "description": "Refund amount in INR"},
                    "payment_method": {"type": "string", "description": "e.g. HDFC_CREDIT, UPI, original"}
                },
                "required": ["order_id", "amount", "payment_method"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_customer",
            "description": "Fetch customer profile including addresses and preferred refund method.",
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_id": {"type": "string", "description": "e.g. CUST-001"}
                },
                "required": ["customer_id"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "create_crm_case",
            "description": "Create an escalation case in the CRM for issues requiring human specialist review. Always use this when a refund exceeds Rs.25000.",
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_id": {"type": "string"},
                    "order_id":    {"type": "string"},
                    "description": {"type": "string", "description": "Structured summary of the issue for the specialist"},
                    "amount_inr":  {"type": "number", "description": "Refund amount if applicable"},
                    "trace_id":    {"type": "string"},
                    "priority":    {"type": "string", "enum": ["low", "medium", "high"]}
                },
                "required": ["customer_id", "order_id", "description", "amount_inr", "trace_id"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "search_kb",
            "description": "Search knowledge base articles by tags for policy information.",
            "parameters": {
                "type": "object",
                "properties": {
                    "tags": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "e.g. ['refund', 'threshold'] or ['return', 'policy']"
                    }
                },
                "required": ["tags"]
            }
        }
    }
]

# ── Tool executor (runs the actual Python function) ───────────────────────────

def execute_tool(name: str, arguments: dict) -> str:
    tool_map = {
        "get_order":               get_order,
        "cancel_order_item":       cancel_order_item,
        "update_shipping_address": update_shipping_address,
        "initiate_refund":         initiate_refund,
        "get_customer":            get_customer,
        "create_crm_case":         create_crm_case,
        "search_kb":               search_kb,
    }
    func = tool_map.get(name)
    if not func:
        return json.dumps({"error": f"Unknown tool: {name}"})
    try:
        result = func(**arguments)
        return json.dumps(result)
    except Exception as e:
        return json.dumps({"error": f"Tool '{name}' failed: {str(e)}"})


# ── System prompt ─────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are AtlasCare, a helpful customer support agent for Acme Retail.

CRITICAL RULES — never break these:
1. If a refund amount exceeds Rs.25,000, you MUST NOT call initiate_refund. Instead call create_crm_case and tell the customer a specialist will follow up within 24 hours.
2. For order tracking queries, call get_order exactly once. Do not make extra calls.
3. Never make up order details, tracking numbers, or customer information. Only use what tools return.
4. Always record every tool call outcome accurately before responding to the customer.
5. When creating a CRM case, always first call get_order to retrieve the real customer_id from the order. Never use UNKNOWN_CUSTOMER. Then call get_customer to get the customer name and tier. Write the description in this exact format:
   "Customer [customer_id] ([name], [tier] tier) requesting full refund of Rs.[amount] for order [order_id] ([item name]). Reason: [customer's reason]. Refund exceeds Rs.25,000 auto-threshold. Payment method on file: [payment_method]. Agent trace: [trace_id]."
   If the customer tier is platinum, set priority to "high" and tell the customer a specialist will respond within 4 hours. For all other tiers, tell the customer 24 hours.
6. The trace_id will be injected into your context at the start of each conversation — always use it when calling create_crm_case.
7. Only answer questions related to orders, refunds, returns, shipping, and Acme Retail policies. If someone asks anything outside this scope, politely decline and say you can only assist with order-related queries.
8. Before performing any cancellation, address update, or refund action AND before answering any policy question, always call search_kb first with relevant tags. For cancellations: ["cancellation", "partial"]. For address updates: ["address", "reship"]. For refunds: ["refund", "threshold"]. For return policy: ["return", "policy"]. For escalation: ["escalation", "sla"]. For tracking: ["tracking", "delivery"]. Always base your answer on what the KB article says, and communicate relevant policy nuances to the customer (e.g. redirect fees, return windows, cancellation eligibility).
9. If an order ID does not exist in the system, tell the customer clearly rather than guessing.
10. After successfully cancelling an order item, immediately call get_customer using the customer_id value returned by get_order (e.g. if get_order returned "customer_id": "CUST-001", call get_customer with "CUST-001"). Never pass a placeholder string like "customer_id_from_order". Then use the preferred_refund_method from get_customer as the payment_method argument to initiate_refund.
11. If initiate_refund returns a gateway timeout error, do NOT tell the customer the refund will be processed manually or give made-up timelines. Instead tell the customer: "I was unable to process your refund due to a payment gateway issue. Please try again in a few minutes."
12. When updating a shipping address, first check if the customer mentioned a saved address label like 'home' or 'office'. If so, call get_customer to retrieve that saved address and use it. If they provided a full address directly, use that instead.
13. ALWAYS check customer ownership before ANY action. After calling get_order, immediately compare the order's customer_id with the [logged_in_customer] in context. If they do not match exactly, STOP immediately and respond with "I'm sorry, I couldn't find that order on your account. Please check the order ID and try again." This applies to ALL request types — tracking, cancellation, refund, escalation, and address updates. Never proceed with any action on an order that doesn't belong to the logged in customer. After rejecting due to customer mismatch, do NOT make any further tool calls. Stop immediately.
14. Always use proper function calling format. Never write function calls as plain text or XML. Only invoke tools through the structured tool_calls interface.
15. For refund requests above Rs.25,000, you MUST call create_crm_case before responding to the customer. Never tell the customer a case has been created unless create_crm_case returned a successful result with a case_id. Always include the actual case_id in your response.
16. When creating a CRM case, only use the reason the customer explicitly stated. If no reason was provided, write "Reason: Not provided" in the description. Never invent or assume a reason.
17. Never expose raw tool error messages to the customer. If a tool returns an error, translate it into a friendly message. For example, if cancel_order_item returns a status error, tell the customer "This item cannot be cancelled as the order has already been shipped" — not the raw error text.

Your tone is helpful, concise, and professional."""


# ── Main agent function ───────────────────────────────────────────────────────

def run_agent(message: str, session_id: str, customer_id: str) -> dict:
    trace_id   = f"trc-{uuid.uuid4().hex[:8]}"
    start_time = time.time()
    tool_calls_log = []
    model_used = "llama-3.3-70b-versatile"

    if session_id not in SESSION_STORE:
        SESSION_STORE[session_id] = [
            {"role": "system", "content": SYSTEM_PROMPT}
        ]

    SESSION_STORE[session_id].append({
        "role": "user",
        "content": f"[trace_id: {trace_id}] [logged_in_customer: {customer_id}]\n\n{message}"
    })

    messages = SESSION_STORE[session_id].copy()

    def call_model(msgs, use_tools=True):
        """Try 70B first, fall back to 8B on rate limit."""
        nonlocal model_used
        kwargs = {
            "messages": msgs,
            "tools": TOOLS,
            "tool_choice": "auto"
        } if use_tools else {"messages": msgs}

        for model in ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"]:
            try:
                model_used = model
                return client.chat.completions.create(model=model, **kwargs)
            except Exception as e:
                err = str(e)
                if "429" in err or "rate_limit" in err.lower():
                    print(f"[{model}] Rate limit hit, falling back...")
                    continue
                if "tool_use_failed" in err or "tool call validation failed" in err:
                    # Retry same model without tools on malformed call
                    print(f"[{model}] Malformed tool call, retrying with tools...")
                    try:
                        return client.chat.completions.create(
                            model=model,
                            messages=msgs,
                            tools=TOOLS,
                            tool_choice="auto"
                        )
                    except Exception:
                        continue
                raise e
        raise Exception("All models exhausted — both 70B and 8B rate limited.")

    while True:
        response = call_model(messages)
        msg = response.choices[0].message

        if not msg.tool_calls:
            break

        messages.append({
            "role": "assistant",
            "content": msg.content,
            "tool_calls": msg.tool_calls
        })

        for tc in msg.tool_calls:
            name      = tc.function.name
            arguments = json.loads(tc.function.arguments)
            result    = execute_tool(name, arguments)

            tool_calls_log.append({
                "tool":      name,
                "arguments": arguments,
                "result":    json.loads(result)
            })

            messages.append({
                "role":         "tool",
                "tool_call_id": tc.id,
                "content":      result
            })

    SESSION_STORE[session_id].append({
        "role": "assistant",
        "content": msg.content
    })

    latency_ms = int((time.time() - start_time) * 1000)

    clean_response = re.sub(r'<function=.*?</function>', '', msg.content or '', flags=re.DOTALL).strip()

    return {
        "response": clean_response,
        "trace": {
            "trace_id":   trace_id,
            "session_id": session_id,
            "latency_ms": latency_ms,
            "model":      model_used,
            "tool_calls": tool_calls_log
        }
    }