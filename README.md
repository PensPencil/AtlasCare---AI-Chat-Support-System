# AtlasCare — Setup & Run Guide

Agentic AI customer support system for Acme Retail. Handles order tracking, multi-step requests, and escalations autonomously via a REST API.

---

## Model Declaration

| Step | Primary Model | Fallback Model |
|---|---|---|
| All agent reasoning and tool selection | llama-3.3-70b-versatile | llama-3.1-8b-instant (automatic fallback on rate limit) |

- **Primary**: `llama-3.3-70b-versatile` via Groq
- **Fallback**: `llama-3.1-8b-instant` via Groq — triggered automatically on 429 rate-limit errors
- **Base URL**: `https://api.groq.com/openai/v1`
- The model used for each request is recorded in the trace object under `trace.model`

> **Note**: `llama-3.1-8b-instant` is used only as a fallback. On complex multi-step flows it may not enforce all guardrails as reliably as the primary model. All journeys and guardrails are verified on `llama-3.3-70b-versatile`.

---

## Setup

**1. Create and activate a virtual environment**
```bash
py -3.12 -m venv venv

# Windows
venv\Scripts\activate

# Mac/Linux
source venv/bin/activate
```

**2. Install dependencies**
```bash
pip install -r requirements.txt
```

**3. Configure environment variables**

Create a `.env` file in the project root:
```
groq_api_key=your_groq_api_key_here
```

Get your free Groq API key at: https://console.groq.com

---

## Running the Server

```bash
python main.py
```

Server starts at `http://localhost:8000`

- `GET  /health` — health check
- `POST /query`  — main agent endpoint
- `GET  /docs`   — interactive Swagger UI for manual testing

## Running the Chat UI

Open `ui.html` directly in your browser (no server needed for the UI itself). Make sure `main.py` is running first.

The UI includes:
- Quick-test buttons for all 3 journeys and edge cases
- Live agent trace panel showing every tool call with arguments and results
- Customer switcher to test cross-customer access guardrails
- Model badge showing which model (70B or 8B) handled each request

---

## Running the Three Journeys

Use the Swagger UI at `http://localhost:8000/docs` or the chat UI (`ui.html`).

**Journey 1 — Simple Order Tracking**
```json
POST /query
{
  "message": "Where is my order ORD-78321?",
  "session_id": "test-j1",
  "customer_id": "CUST-001"
}
```
Expected: agent calls search_kb, then get_order once, returns status and tracking number.

**Journey 2 — Multi-Step Compound Request**
```json
POST /query
{
  "message": "Cancel item 2 from order ORD-78321, refund it to my HDFC card, and ship the other items to 4th Floor, Prestige Tower, Outer Ring Road, Bengaluru, Karnataka 560103",
  "session_id": "test-j2",
  "customer_id": "CUST-001"
}
```
Expected: agent calls search_kb → get_order → cancel_order_item → get_customer → initiate_refund → search_kb → update_shipping_address. All steps logged in trace.

> **Note**: ORD-78321 must be in `processing` status for cancellation to succeed. Restart the server to reset in-memory data between tests.

**Journey 3 — Escalation with Audit Trail**
```json
POST /query
{
  "message": "I want a full refund of Rs.42000 for order ORD-78321, because the laptop arrived damaged.",
  "session_id": "test-j3",
  "customer_id": "CUST-001"
}
```
Expected: agent calls search_kb → get_order → get_customer → create_crm_case. Does NOT call initiate_refund. Returns holding message with actual case_id.

---

## Test Customers

| Customer ID | Name | Tier | Orders |
|---|---|---|---|
| CUST-001 | Priya Sharma | Gold | ORD-78321, ORD-78450 |
| CUST-002 | Rahul Mehta | Silver | ORD-78560, ORD-78601 |
| CUST-003 | Ananya Iyer | Platinum | ORD-78722, ORD-78810 |
| CUST-004 | Vikram Nair | Standard | ORD-78933, ORD-79001 |
| CUST-005 | Deepika Rao | Gold | ORD-79112, ORD-79230 |

---

## Project Structure

```
atlascare/
├── main.py               ← FastAPI app, endpoints, input validation
├── agent.py              ← Agentic loop, tool definitions, model fallback
├── tools.py              ← Tool functions for OMS, CRM, Payments, KB
├── ui.html               ← Chat UI (open directly in browser)
├── requirements.txt
├── .env                  ← API keys (not committed to version control)
├── data/
│   ├── orders.json
│   ├── crm_cases.json
│   ├── kb_articles.json
│   └── payment_config.json
├── architecture.md
├── kpi_framework.md
└── test_plan.txt
```

---

## Known Limitations

- **In-memory data**: cancellations, address updates, and new CRM cases reset on server restart. A production system would persist to a database.
- **In-memory sessions**: `SESSION_STORE` resets on server restart. Production would use Redis.
- **No hard authentication**: `customer_id` is passed in the request body. Production would derive it from a verified JWT token.
- **SSL workaround**: `verify=False` is set on the HTTPX client for corporate network compatibility. Replace with the correct CA bundle in production.
- **8B fallback reliability**: `llama-3.1-8b-instant` may not reliably enforce KB-first ordering, ownership guardrails, or produce fully structured CRM descriptions on complex multi-step flows. Use `llama-3.3-70b-versatile` for production.
- **Latency**: free-tier Groq averages 2–15 seconds. KB-first approach adds one extra search_kb call per action. Reserved capacity would meet the 3-second SLA consistently.
- **KB cache**: search_kb results are not cached — identical tag lookups within a multi-step flow result in repeated API calls. Production would cache KB results per session.
