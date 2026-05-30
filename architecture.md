# AtlasCare — Architecture Document

## Overview

AtlasCare is an agentic AI layer built on top of Acme Retail's existing enterprise stack. It autonomously handles Tier-1 customer support interactions across order tracking, multi-step compound requests, and escalations — while safely handing off to specialists when required.

---

## Agent Design

### Planning Approach

AtlasCare uses a **ReAct-style agentic loop** — the LLM reasons about the user's request, decides which tool to call, observes the result, and repeats until it has enough information to respond. This loop is implemented natively via the OpenAI-compatible function-calling interface exposed by Groq.

The agent does not use a static plan. Instead, it dynamically decides the sequence of tool calls based on what each tool returns. For example, in Journey 2, the agent should ideally call `search_kb` first to check cancellation policy, then `get_order` to verify ownership and order status, then `cancel_order_item`, then `get_customer` for the preferred refund method, then `initiate_refund`, then `search_kb` again for address policy, and finally `update_shipping_address` — without being explicitly told this sequence.

### Tool-Call Strategy

Each downstream system is wrapped as a Python function and described to the LLM as a tool:

| Tool | System | Purpose |
|---|---|---|
| `get_order` | OMS | Fetch order status, tracking, line items |
| `cancel_order_item` | OMS | Partial cancellation by line_id (placed/processing only) |
| `update_shipping_address` | OMS | Update delivery address |
| `initiate_refund` | Payments | Process refunds up to Rs.25,000 |
| `get_customer` | CRM | Fetch customer profile and addresses |
| `create_crm_case` | CRM | Create escalation case with trace linkage |
| `search_kb` | KB | Retrieve policy articles by tag |

The LLM selects tools via `tool_choice: auto`. Tool results are fed back into the conversation history so the agent can chain multiple calls in a single interaction.

### KB-First Policy Approach

Before performing any action (cancellation, refund, address update) or answering any policy question, the agent always calls `search_kb` first with relevant tags. This ensures:

- The agent's response is grounded in actual policy content, not model knowledge
- Policy nuances are proactively communicated to the customer (e.g. Rs.50 redirect fee for address changes after dispatch, 7-day return window for electronics)
- The agent never acts on stale or hallucinated policy information

Tag mapping used by the agent:

| Action / Query | KB Tags |
|---|---|
| Cancellation | `["cancellation", "partial"]` |
| Address update | `["address", "reship"]` |
| Refund | `["refund", "threshold"]` |
| Return policy question | `["return", "policy"]` |
| Escalation process | `["escalation", "sla"]` |
| Tracking / delivery | `["tracking", "delivery"]` |

### Guardrail Implementation

Guardrails are enforced at two layers:

**Layer 1 — LLM instruction (system prompt):**
The system prompt explicitly instructs the agent to:
- Never call `initiate_refund` for amounts exceeding Rs.25,000 — always create a CRM case instead
- Always verify order ownership before any action — if the order's `customer_id` does not match the logged-in customer, reject immediately without leaking any data
- Never proceed with any action after an ownership mismatch — no further tool calls
- Only answer questions related to orders, refunds, returns, shipping, and Acme Retail policies
- Never invent reasons, customer names, or order details
- Always call `search_kb` before acting to check policy constraints
- Never expose raw tool error messages to the customer — translate to friendly language

**Layer 2 — Code enforcement (tools.py):**

- `initiate_refund` independently checks the amount against the Rs.25,000 threshold and returns an error if exceeded — regardless of what the LLM decides
- `cancel_order_item` enforces the cancellation policy: only `placed` or `processing` orders can have items cancelled. Attempts on `shipped`, `delivered`, or `cancelled` orders return a policy error
- `update_shipping_address` blocks address updates on `delivered` orders
- Payment gateway retry logic: up to 3 automatic retries on timeout before returning an error

### Customer Ownership Guardrail

Every request includes a `[logged_in_customer: CUST-XXX]` context tag injected into the user message. After calling `get_order`, the agent compares the order's `customer_id` against this tag. If they do not match, the agent immediately responds with a generic error and makes no further tool calls — ensuring no order data from another customer is ever exposed.

### Multi-Turn Memory

Conversation history is maintained per session using an in-memory `SESSION_STORE` dictionary keyed by `session_id`. Each request loads the full history and appends the new message before calling the LLM, enabling the agent to reference previous messages in the same session (e.g. "cancel item 2" followed by "what items are in that order?").

### Model Fallback

The agent tries `llama-3.3-70b-versatile` (primary) first. On a 429 rate-limit error, it automatically falls back to `llama-3.1-8b-instant`. The model used for each request is tracked in the trace object under `model`. If both models are exhausted, a clean error is returned to the caller.

### Observability Hooks

Every `/query` request produces a structured trace object:

```json
{
  "trace_id":   "trc-e40ee8bd",
  "session_id": "test-session-3",
  "latency_ms": 7730,
  "model":      "llama-3.3-70b-versatile",
  "tool_calls": [
    {
      "tool":      "search_kb",
      "arguments": { "tags": ["refund", "threshold"] },
      "result":    { "articles": ["..."] }
    },
    {
      "tool":      "get_order",
      "arguments": { "order_id": "ORD-78321" },
      "result":    { "..." : "..." }
    }
  ]
}
```

- `trace_id` is a UUID generated per request and passed into the agent context, ensuring CRM cases are always linked back to the originating interaction
- `model` records which model handled the request — useful for diagnosing fallback behaviour
- `tool_calls` logs every tool invoked, its arguments, and its result — success or failure
- `latency_ms` measures end-to-end wall-clock time for the full agentic loop

---

## System Architecture

```
User Request (message + session_id + customer_id)
     │
     ▼
POST /query  (FastAPI + CORS)
     │
     ├── Input validation (empty message / session_id check)
     │
     ▼
run_agent()  (agent.py)
     │
     ├── Load session history from SESSION_STORE
     ├── Inject [trace_id] and [logged_in_customer] into user message
     │
     ▼
call_model()  — tries 70B, falls back to 8B on rate limit
     │
     ├── llama-3.3-70b-versatile (primary)
     └── llama-3.1-8b-instant    (rate-limit fallback)
          │
          ▼
     tool_calls[] — KB-first ordering enforced by system prompt
          │
          ├── search_kb()               → KB (always first for actions/policy)
          ├── get_order()               → OMS (orders.json)
          ├── cancel_order_item()       → OMS (placed/processing only)
          ├── update_shipping_address() → OMS
          ├── initiate_refund()         → Payments (threshold + retry guard)
          ├── get_customer()            → CRM
          ├── create_crm_case()         → CRM
          └── search_kb()               → KB (repeated for multi-action flows)
          │
          ▼
     Tool result fed back into message history
          │
          ▼ (loop until no more tool calls)
     Clean response (XML stripped) + trace object returned to caller
```

---

## Known Limitations

- **In-memory data**: cancellations, address updates, and new CRM cases are held in memory and reset on server restart. A production system would persist to a database (PostgreSQL or similar).
- **In-memory session store**: `SESSION_STORE` is a Python dictionary — it resets on server restart and does not scale across multiple instances. Production would use Redis.
- **Latency**: the free-tier Groq endpoint averages 2–15 seconds depending on model and load. The KB-first approach adds one extra tool call per action, increasing latency slightly. A production deployment with reserved capacity would meet the 3-second SLA consistently.
- **SSL workaround**: `verify=False` is set on the HTTPX client to work around corporate network SSL certificate interception. This should be replaced with the correct CA bundle in production.
- **8B fallback limitations**: `llama-3.1-8b-instant` may not reliably enforce ownership guardrails, KB-first ordering, or produce fully structured CRM descriptions on complex multi-step flows. It is intended only as a rate-limit fallback. The primary model `llama-3.3-70b-versatile` handles all journeys correctly.
- **No persistent authentication**: `customer_id` is passed in the request body. A production system would derive it from a verified JWT token.
