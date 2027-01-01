"""Tests for the MCP Tool Orchestrator (stdlib unittest, no API key needed)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import MCPOrchestrator, MockMCPServer, build_demo_servers  # noqa: E402


class TestOrchestrator(unittest.TestCase):
    def test_discovers_tools_from_all_servers(self):
        agent = MCPOrchestrator(build_demo_servers())
        self.assertEqual(
            set(agent.tools),
            {"search_docs", "get_customer", "create_ticket", "send_email"},
        )

    def test_risky_tool_blocked_without_approval(self):
        agent = MCPOrchestrator(build_demo_servers())  # approve=None -> deny
        out = agent.run("Find the refund policy and email it to the customer")
        statuses = {t["step"]: t["status"] for t in out["trace"]}
        self.assertEqual(statuses["search_docs"], "ok")
        self.assertEqual(statuses["send_email"], "blocked")

    def test_risky_tool_runs_with_approval(self):
        agent = MCPOrchestrator(build_demo_servers(),
                                approve=lambda tool, args: True)
        out = agent.run("Find the refund policy and email it to the customer")
        self.assertTrue(any("Email sent" in r for r in out["results"]))

    def test_previous_result_flows_into_next_step(self):
        agent = MCPOrchestrator(build_demo_servers(),
                                approve=lambda tool, args: True)
        out = agent.run("Find the shipping policy and send an email")
        self.assertTrue(any("Shipping policy" in r for r in out["results"]))

    def test_retries_then_succeeds(self):
        server = MockMCPServer("flaky")
        calls = {"n": 0}

        @server.tool("search_docs", "Flaky search")
        def search_docs(query: str) -> str:
            calls["n"] += 1
            if calls["n"] < 3:
                raise ConnectionError("server busy")
            return "found it"

        agent = MCPOrchestrator([server], max_retries=3)
        out = agent.run("Find the refund policy")
        self.assertIn("found it", out["results"])
        self.assertEqual(calls["n"], 3)


if __name__ == "__main__":
    unittest.main()
