# MCP Tool Orchestrator 🤖🔌

An **Agentic AI** system built on the **Model Context Protocol (MCP)** pattern — the
2025/2026 standard for connecting AI agents to tools. Instead of hard-coding tools
into the agent, the agent **discovers tools from MCP servers at runtime**, plans a
sequence of tool calls for a user goal, executes them with retries, asks a human
to approve risky actions (**human-in-the-loop**), and keeps a full execution trace.

> Built by **Merhan Mahmoud** — Agentic AI Engineer.

## Why MCP?

| Hard-coded tools | MCP tool discovery |
|---|---|
| Agent code changes for every new tool | New server = new tools, zero agent changes |
| Each integration is bespoke | One protocol: `tools/list` + `tools/call` |
| Hard to govern risky actions | Central approval gate per tool |

## Architecture

```mermaid
flowchart LR
    U[User goal] --> P[Planner]
    subgraph MCP Servers
        KB[knowledge-base<br/>search_docs]
        CRM[crm<br/>get_customer · create_ticket]
        MAIL[mail<br/>send_email]
    end
    P -->|discover: tools/list| KB & CRM & MAIL
    P --> A{Risky tool?}
    A -->|yes| H[Human approval]
    A -->|no| E[Execute with retries]
    H -->|approved| E
    H -->|denied| B[Blocked + traced]
    E --> T[Execution trace + results]
```

## Features

- **Dynamic tool discovery** — tools are listed from MCP servers at startup, never hard-coded in the planner.
- **Planning** — a goal is decomposed into ordered tool steps, each with a human-readable reason.
- **Human-in-the-loop approval** — risky tools (`send_email`, `create_ticket`) are blocked until a human approves.
- **Retries with backoff** — transient tool failures are retried automatically.
- **Result chaining** — output of one step feeds the next (e.g. found policy → email body).
- **Full trace** — every step is logged as `ok / blocked / retried / failed` for observability and evals.
- **Zero dependencies** — the demo uses in-process mock MCP servers and runs with no API key.

## Quick start

```bash
python app.py "Find the refund policy and email a summary to the customer"
# send_email is risky -> blocked without approval

python app.py --approve "Find the refund policy and email a summary to the customer"
# approved -> email step executes, full JSON trace printed
```

Example output (trimmed):

```json
{
  "goal": "Find the refund policy and email a summary to the customer",
  "discovered_tools": ["create_ticket", "get_customer", "search_docs", "send_email"],
  "plan": [
    {"tool": "search_docs", "reason": "Goal needs information from the knowledge base"},
    {"tool": "get_customer", "reason": "Goal mentions a customer"},
    {"tool": "send_email", "reason": "Goal asks to notify by email"}
  ],
  "results": [
    "Refund policy: full refund within 30 days, processed in 5 business days.",
    "Customer Demo Customer: plan=Pro, status=active, since=2024.",
    "Email sent to customer@example.com: Customer Demo Customer: plan=Pro..."
  ]
}
```

## Tests

```bash
python -m unittest discover -s tests -v
```

Covers tool discovery, approval blocking/granting, result chaining, and retry behaviour.

## Going to production

1. Replace `MockMCPServer` with a real MCP client transport (stdio / SSE / streamable HTTP) — the orchestrator interface (`list_tools` / `call_tool`) stays the same.
2. Swap the keyword planner for an LLM planner (OpenAI / LangGraph) that emits the same `Step` objects.
3. Persist the trace to an observability stack (Langfuse / OpenTelemetry) and add evals on plan quality.
4. Put the approval gate behind a UI (Slack / web) instead of a CLI flag.

## Tech stack

Python 3.10+ · MCP (Model Context Protocol) pattern · Human-in-the-loop · Agent observability / tracing

## License

MIT
