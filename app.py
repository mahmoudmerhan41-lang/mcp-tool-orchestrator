"""
MCP Tool Orchestrator
=====================
An Agentic AI system built around the Model Context Protocol (MCP) pattern:
instead of hard-coding tools into the agent, the agent *discovers* tools from
MCP servers at runtime, plans a sequence of tool calls for a user goal,
executes them with retries, asks a human to approve risky actions
(human-in-the-loop), and keeps a full execution trace.

The demo ships with in-process mock MCP servers so it runs anywhere with no
API key. Swap `MockMCPServer` for a real MCP client transport (stdio / SSE /
streamable HTTP) and the orchestrator stays exactly the same.

Run:
    python app.py "Find the refund policy and email a summary to the customer"
    python app.py --approve "Find the refund policy and email a summary"
"""

from __future__ import annotations

import argparse
import json
import time
from dataclasses import dataclass, field
from typing import Callable


# --------------------------------------------------------------------------- #
# MCP layer: servers expose tools, the agent discovers them dynamically       #
# --------------------------------------------------------------------------- #
@dataclass
class Tool:
    name: str
    description: str
    server: str
    risky: bool = False          # risky tools need human approval first
    handler: Callable[..., str] = field(default=lambda **_: "", repr=False)


class MockMCPServer:
    """Stand-in for a real MCP server (knowledge base, CRM, mail, ...)."""

    def __init__(self, name: str):
        self.name = name
        self._tools: dict[str, Tool] = {}

    def tool(self, name: str, description: str, risky: bool = False):
        def decorator(fn):
            self._tools[name] = Tool(name, description, self.name, risky, fn)
            return fn
        return decorator

    def list_tools(self) -> list[Tool]:
        """MCP `tools/list` equivalent."""
        return list(self._tools.values())

    def call_tool(self, name: str, arguments: dict) -> str:
        """MCP `tools/call` equivalent."""
        return self._tools[name].handler(**arguments)


def build_demo_servers() -> list[MockMCPServer]:
    kb = MockMCPServer("knowledge-base")
    crm = MockMCPServer("crm")
    mail = MockMCPServer("mail")

    @kb.tool("search_docs", "Search internal documents for a topic")
    def search_docs(query: str) -> str:
        docs = {
            "refund": "Refund policy: full refund within 30 days, "
                      "processed in 5 business days.",
            "shipping": "Shipping policy: free above $50, 2-4 business days.",
        }
        for key, text in docs.items():
            if key in query.lower():
                return text
        return "No matching document found."

    @crm.tool("get_customer", "Look up a customer record by name")
    def get_customer(name: str) -> str:
        return f"Customer {name}: plan=Pro, status=active, since=2024."

    @crm.tool("create_ticket", "Create a support ticket", risky=True)
    def create_ticket(title: str) -> str:
        return f"Ticket created: '{title}' (id=T-{abs(hash(title)) % 9000 + 1000})"

    @mail.tool("send_email", "Send an email to a customer", risky=True)
    def send_email(to: str, body: str) -> str:
        return f"Email sent to {to}: {body[:80]}..."

    return [kb, crm, mail]


# --------------------------------------------------------------------------- #
# Agent layer: discover -> plan -> approve -> execute (with retries) -> trace #
# --------------------------------------------------------------------------- #
@dataclass
class Step:
    tool: str
    arguments: dict
    reason: str


@dataclass
class TraceEvent:
    step: str
    status: str                 # ok | blocked | retried | failed
    detail: str


class MCPOrchestrator:
    def __init__(self, servers: list[MockMCPServer],
                 approve: Callable[[Tool, dict], bool] | None = None,
                 max_retries: int = 2):
        self.servers = {s.name: s for s in servers}
        self.tools: dict[str, Tool] = {}
        for server in servers:                       # dynamic discovery
            for tool in server.list_tools():
                self.tools[tool.name] = tool
        self.approve = approve or (lambda tool, args: False)
        self.max_retries = max_retries
        self.trace: list[TraceEvent] = []

    # -- planning ---------------------------------------------------------- #
    def plan(self, goal: str) -> list[Step]:
        """Keyword planner for the demo; replace with an LLM planner in prod."""
        g = goal.lower()
        steps: list[Step] = []
        if any(w in g for w in ("find", "search", "policy", "look up")):
            topic = "refund" if "refund" in g else "shipping" if "shipping" in g else g
            steps.append(Step("search_docs", {"query": topic},
                              "Goal needs information from the knowledge base"))
        if "customer" in g:
            steps.append(Step("get_customer", {"name": "Demo Customer"},
                              "Goal mentions a customer"))
        if "ticket" in g:
            steps.append(Step("create_ticket", {"title": goal[:60]},
                              "Goal asks to open a ticket"))
        if "email" in g or "send" in g:
            steps.append(Step("send_email",
                              {"to": "customer@example.com", "body": "{previous}"},
                              "Goal asks to notify by email"))
        return steps

    # -- execution --------------------------------------------------------- #
    def run(self, goal: str) -> dict:
        steps = self.plan(goal)
        results: list[str] = []
        for step in steps:
            tool = self.tools[step.tool]
            args = {k: (results[-1] if v == "{previous}" and results else v)
                    for k, v in step.arguments.items()}

            if tool.risky and not self.approve(tool, args):
                self.trace.append(TraceEvent(
                    step.tool, "blocked",
                    "Risky tool needs human approval (not granted)"))
                results.append(f"[blocked] {step.tool} awaiting approval")
                continue

            last_error = None
            for attempt in range(self.max_retries + 1):
                try:
                    output = self.servers[tool.server].call_tool(step.tool, args)
                    self.trace.append(TraceEvent(step.tool, "ok", output))
                    results.append(output)
                    break
                except Exception as exc:                       # retry w/ backoff
                    last_error = exc
                    self.trace.append(TraceEvent(
                        step.tool, "retried", f"attempt {attempt + 1}: {exc}"))
                    time.sleep(0.05 * (attempt + 1))
            else:
                self.trace.append(TraceEvent(step.tool, "failed", str(last_error)))
                results.append(f"[failed] {step.tool}: {last_error}")

        return {
            "goal": goal,
            "discovered_tools": sorted(self.tools),
            "plan": [{"tool": s.tool, "reason": s.reason} for s in steps],
            "results": results,
            "trace": [vars(t) for t in self.trace],
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="MCP Tool Orchestrator demo")
    parser.add_argument("goal", nargs="?",
                        default="Find the refund policy and email a summary "
                                "to the customer")
    parser.add_argument("--approve", action="store_true",
                        help="Approve risky tools (send_email, create_ticket)")
    args = parser.parse_args()

    agent = MCPOrchestrator(
        build_demo_servers(),
        approve=(lambda tool, a: True) if args.approve else None,
    )
    print(json.dumps(agent.run(args.goal), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
