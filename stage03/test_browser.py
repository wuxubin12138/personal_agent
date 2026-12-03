import http.client
import importlib.util
import json
import re
import tempfile
import unittest
from pathlib import Path

from runtime_core import ScriptedModel, ToolCall, Turn
from stage03.browser import browser_tools
from stage03.network import NetworkPolicy, demo_network


class NetworkPolicyTests(unittest.TestCase):
    def test_blacklist_takes_precedence_over_allowlist(self):
        policy = NetworkPolicy(
            frozenset({"http://localhost:8080", "http://127.0.0.1:8080"}),
            frozenset({"localhost"}),
        )
        self.assertEqual(policy.check("http://localhost:8080/", "GET"), "domain-denied")
        self.assertIsNone(policy.check("http://127.0.0.1:8080/", "GET"))

    def test_origin_includes_port_and_transport(self):
        policy = NetworkPolicy(frozenset({"http://127.0.0.1:8080"}))
        for url in ("http://127.0.0.1:8081/", "https://127.0.0.1:8080/", "file:///notes"):
            with self.subTest(url=url):
                self.assertIsNotNone(policy.check(url, "GET"))

    def test_policy_rejects_credentials_and_mutating_methods(self):
        policy = NetworkPolicy(frozenset({"http://127.0.0.1:8080"}))
        self.assertIsNotNone(policy.check("http://foo@127.0.0.1:8080/", "GET"))
        self.assertIsNotNone(policy.check("http://127.0.0.1:8080/", "POST"))


class ProxyTests(unittest.TestCase):
    def test_proxy_checks_redirect_destination_as_a_new_request(self):
        with demo_network() as network:
            connection = http.client.HTTPConnection(*network.proxy_address, timeout=5)
            self.addCleanup(connection.close)
            connection.request("GET", f"{network.origin}/redirect")
            response = connection.getresponse()
            self.assertEqual(response.status, 302)
            destination = response.getheader("Location")
            response.read()
            connection.request("GET", destination)
            response = connection.getresponse()
            self.assertEqual(response.status, 403)
            response.read()
            self.assertEqual(network.fixture_requests, ["/redirect"])

    def test_proxy_rejects_tunnels_and_writes(self):
        with demo_network() as network:
            connection = http.client.HTTPConnection(*network.proxy_address, timeout=5)
            self.addCleanup(connection.close)
            for method, target in (("CONNECT", "localhost:443"), ("POST", f"{network.origin}/")):
                with self.subTest(method=method):
                    connection.request(method, target)
                    response = connection.getresponse()
                    self.assertEqual(response.status, 403)
                    response.read()
            self.assertEqual(network.fixture_requests, [])


@unittest.skipUnless(importlib.util.find_spec("playwright"), "Playwright is not installed")
class ChromiumTests(unittest.TestCase):
    def test_page_actions_use_proxy_and_subresources_follow_policy(self):
        with demo_network() as network, browser_tools(network) as browser:
            browser.open(network.origin)
            browser.fill("#name", "本地 Agent")
            browser.click("#preview")
            self.assertEqual(browser.extract("#result"), "你好，本地 Agent！")
            self.assertIn("/style.css", network.fixture_requests)
            self.assertNotIn("/denied.js", network.fixture_requests)
            self.assertTrue(any(event["decision"] == "domain-denied" for event in network.events))
            self.assertTrue(any(event["layer"] == "proxy" and event["status"] == 200 for event in network.events))

    def test_redirect_from_allowed_page_does_not_reach_blocked_host(self):
        with demo_network() as network, browser_tools(network) as browser:
            with self.assertRaises(ValueError):
                browser.open(f"{network.origin}/redirect")
            self.assertIn("/redirect", network.fixture_requests)
            self.assertNotIn("/denied", network.fixture_requests)
            self.assertTrue(any(event["decision"] == "domain-denied" for event in network.events))

    def test_agent_final_answer_uses_text_returned_by_browser(self):
        from stage03.demo import run_demo

        answer, events = run_demo("课程同学")
        self.assertEqual(answer, "你好，课程同学！")
        self.assertEqual(
            [event["tool"] for event in events if event["layer"] == "airlock"],
            ["browser_open", "browser_fill", "browser_click", "browser_extract"],
        )

    def test_live_task_and_persisted_audit_omit_argument_and_query_values(self):
        from stage03.demo import run_demo

        task = "请打开实验页并读取问候语"
        private_text = "private-fill-value"
        private_query = "private-query-value"

        def task_turn(messages):
            prompt = messages[0]["content"]
            self.assertIn(task, prompt)
            origin = re.search(r"http://127\.0\.0\.1:\d+", prompt).group()
            actions = (
                ("browser_open", {"url": f"{origin}/?sample={private_query}"}),
                ("browser_fill", {"selector": "#name", "text": private_text}),
                ("browser_click", {"selector": "#preview"}),
                ("browser_extract", {"selector": "#result"}),
            )
            return Turn(calls=tuple(ToolCall(str(index), name, json.dumps(args))
                                    for index, (name, args) in enumerate(actions)))

        def final_turn(messages):
            return Turn(json.loads(messages[-1]["content"])["value"])

        model = ScriptedModel([task_turn, final_turn])
        with tempfile.TemporaryDirectory() as folder:
            audit_path = Path(folder) / "audit.jsonl"
            answer, events = run_demo(model=model, task=task, audit_path=audit_path)
            log = audit_path.read_text(encoding="utf-8")

        self.assertEqual(answer, f"你好，{private_text}！")
        self.assertTrue(any(event["layer"] == "proxy" for event in events))
        self.assertEqual([json.loads(line) for line in log.splitlines()], events)
        for private_value in (task, private_text, private_query):
            self.assertNotIn(private_value, log)
