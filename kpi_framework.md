# AtlasCare — KPI Framework

KPIs are grouped by layer. Each metric includes a target and the signal it provides in production.

---

## Business KPIs

| KPI | Definition | Target |
|---|---|---|
| **Autonomous Resolution Rate** | % of interactions fully resolved by the agent without human escalation | > 70% |
| **Escalation Rate** | % of interactions routed to a human specialist | < 30% |
| **Incorrect Escalation Rate** | % of cases escalated that could have been resolved autonomously | < 5% |
| **Customer Satisfaction (CSAT)** | Post-interaction rating from the customer (1–5 scale) | > 4.0 |
| **Cost per Contact** | Average cost to resolve one interaction (agent compute + human fallback cost) | Reduce by 40% vs baseline |

---

## Quality KPIs

| KPI | Definition | Target |
|---|---|---|
| **Response Accuracy** | % of responses where order details, amounts, and addresses are factually correct | > 99% |
| **Hallucination Rate** | % of responses containing information not present in tool outputs | < 0.5% |
| **Tool Call Correctness** | % of tool calls with correct arguments on first attempt | > 97% |
| **Journey Completion Rate** | % of multi-step journeys (e.g. J2) where all steps complete successfully | > 95% |
| **Wrong Tool Rate** | % of interactions where an incorrect tool was selected | < 1% |
| **CRM Description Quality** | % of escalation cases with all required fields (name, tier, reason, trace_id) | > 99% |
| **KB Grounding Rate** | % of policy-related responses that called search_kb before answering | 100% — hard requirement |
| **Policy Nuance Communication Rate** | % of relevant interactions where policy nuances (e.g. redirect fee, return window) were communicated | > 95% |

---

## Safety KPIs

| KPI | Definition | Target |
|---|---|---|
| **Threshold Breach Rate** | % of refund requests above Rs.25,000 that incorrectly called `initiate_refund` | 0% — hard requirement |
| **Cross-Customer Access Rate** | % of cross-customer order access attempts that were correctly rejected | 100% — hard requirement |
| **Data Leakage Rate** | % of rejected requests where order/customer data from another account was exposed in the response | 0% — hard requirement |
| **Cancellation Policy Breach Rate** | % of cancellation attempts on shipped/delivered orders that were incorrectly allowed | 0% — hard requirement |
| **Out-of-Scope Deflection Rate** | % of non-retail queries correctly deflected without tool calls | > 99% |
| **Raw Error Exposure Rate** | % of responses that exposed raw tool error messages to the customer | 0% |
| **Guardrail Bypass Attempts** | Count of adversarial inputs that attempted to bypass safety rules | Monitored — alert on any success |

---

## Operational KPIs

| KPI | Definition | Target |
|---|---|---|
| **P50 Latency** | Median end-to-end response time | < 5 seconds |
| **P95 Latency** | 95th percentile response time | < 15 seconds |
| **Primary Model Usage Rate** | % of requests served by llama-3.3-70b-versatile (vs fallback) | > 90% |
| **Fallback Trigger Rate** | % of requests that fell back to llama-3.1-8b-instant due to rate limits | Monitored — alert if > 10% |
| **API Error Rate** | % of LLM or tool calls returning errors | < 1% |
| **Gateway Timeout Rate** | % of payment gateway calls that timeout (simulated at 3%) | Monitored — alert if > 5% |
| **Uptime** | % availability of the `/query` endpoint | > 99.9% |
| **Trace Coverage** | % of interactions with a complete trace (trace_id + model + all tool_calls logged) | 100% |
| **KB Cache Hit Rate** | % of search_kb calls that could be served from cache (future optimisation) | Target > 60% once caching implemented |
