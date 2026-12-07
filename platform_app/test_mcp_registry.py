import asyncio
import importlib.util
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from platform_app.backend.mcp import client, inventory


class RegistryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "servers.toml"
        config = patch.object(client, "CONFIG_PATH", self.path)
        config.start()
        self.addCleanup(config.stop)

    def test_empty_registry_can_be_initialized_and_listed_without_a_server(self):
        with patch.object(client, "open_mcp_session", side_effect=AssertionError("unexpected launch")):
            self.assertEqual(client.list_registered_servers(), [])
            self.assertIsNone(client.register_server("stock-local", "stage07.mcp_server"))
            client.register_server("inventory", "stage07.mcp_server")
            self.assertEqual(client.list_registered_servers(), ["inventory", "stock-local"])
            self.assertEqual(client.load_server_module("stock-local"), "stage07.mcp_server")

    def test_invalid_aliases_and_modules_leave_catalogue_unchanged(self):
        before = b'[servers.inventory]\nmodule = "stage07.mcp_server"\n'
        self.path.write_bytes(before)
        invalid = [("bad.name", "stage07.mcp_server"), ("../catalog", "stage07.mcp_server"),
                   ("inventory", "os"), ("a" * 65, "stage07.mcp_server")]
        for name, module in invalid:
            with self.subTest(name=name, module=module):
                with self.assertRaises(ValueError):
                    client.register_server(name, module)
        self.assertEqual(self.path.read_bytes(), before)

    def test_corrupt_registry_is_preserved_when_rejecting_a_write(self):
        before = b'[servers.inventory\nmodule = "stage07.mcp_server"\n'
        self.path.write_bytes(before)
        with self.assertRaises(ValueError):
            client.list_registered_servers()
        with self.assertRaises(ValueError):
            client.register_server("inventory", "stage07.mcp_server")
        self.assertEqual(self.path.read_bytes(), before)

    def test_alias_writes_keep_entries_from_other_threads(self):
        names = [f"inventory-{number}" for number in range(15)]
        with ThreadPoolExecutor(max_workers=5) as executor:
            list(executor.map(lambda name: client.register_server(name, "stage07.mcp_server"), names))
        self.assertEqual(client.list_registered_servers(), sorted(names))

    def test_denied_inventory_input_does_not_launch_mcp(self):
        with patch.object(inventory, "open_mcp_session", side_effect=AssertionError("unexpected launch")):
            for args in ([], [["", 5]], [["a", True]], [["a", 1001]], [["a", 2, 3]]):
                with self.subTest(args=args), self.assertRaises(ValueError):
                    inventory.run_inventory_total(args)

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "optional MCP SDK unavailable")
    def test_selected_alias_discovers_tools_and_inventory_uses_fixed_alias(self):
        client.register_server("stock-local", "stage07.mcp_server")
        self.assertEqual(asyncio.run(client.list_tool_names("stock-local")), ["inventory_total"])
        with self.assertRaises(ValueError):
            inventory.run_inventory_total([["笔记本", 4]])
        client.register_server("inventory", "stage07.mcp_server")
        self.assertEqual(inventory.run_inventory_total([["笔记本", 4], ["橡皮", 1]]), 5)


if __name__ == "__main__":
    unittest.main()
