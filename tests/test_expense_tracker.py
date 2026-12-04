"""Unit and MCP integration tests for ExpressDB and Expense Tracker MCP."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path

from fastmcp import Client
from fastmcp.exceptions import ToolError

import main
from expance_tracker_mcp.express_db import ExpressDB
from expance_tracker_mcp.server import create_server


class ExpressDBTests(unittest.TestCase):
    """Direct tests for the ExpressDB SQLite persistence layer."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "express.db"
        self.db = ExpressDB(self.db_path)

    def tearDown(self) -> None:
        self.db.close()
        self.temp_dir.cleanup()

    def test_schema_initialized(self) -> None:
        self.assertTrue(self.db_path.exists())
        conn = sqlite3.connect(self.db_path)
        try:
            tables = {
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            self.assertIn("expenses", tables)
        finally:
            conn.close()

    def test_add_and_list_expenses(self) -> None:
        first = self.db.add_expense(
            amount=12.5,
            category=" Food ",
            date_str="2026-12-01",
            subcategory=" Coffee ",
            note=" Morning latte ",
        )
        second = self.db.add_expense(
            amount=45.0,
            category="Transport",
        )

        self.assertEqual(first["category"], "Food")
        self.assertEqual(first["subcategory"], "Coffee")
        self.assertEqual(first["note"], "Morning latte")
        self.assertEqual(second["date"], date.today().isoformat())

        listed = self.db.list_expenses()
        self.assertEqual(listed["count"], 2)
        self.assertEqual(listed["total_matching"], 2)
        self.assertEqual(listed["total_amount"], 57.5)
        self.assertEqual([item["id"] for item in listed["expenses"]], [second["id"], first["id"]])

    def test_list_filters_and_pagination(self) -> None:
        self.db.add_expense(10.0, "Food", "2026-11-01", "Snacks", "Chips")
        self.db.add_expense(25.5, "food", "2026-11-15", "Groceries", "Veggies")
        self.db.add_expense(100.0, "Bills", "2026-11-20", "Internet", "Monthly plan")

        food_only = self.db.list_expenses(category="FOOD")
        self.assertEqual(food_only["total_matching"], 2)
        self.assertEqual(food_only["total_amount"], 35.5)

        date_filtered = self.db.list_expenses(
            start_date="2026-11-10",
            end_date="2026-11-20",
            limit=1,
            offset=1,
        )
        self.assertEqual(date_filtered["total_matching"], 2)
        self.assertEqual(date_filtered["count"], 1)
        self.assertEqual(date_filtered["total_amount"], 125.5)
        self.assertEqual(date_filtered["expenses"][0]["category"], "food")

    def test_summarize_expenses(self) -> None:
        empty_summary = self.db.summarize_expenses()
        self.assertEqual(empty_summary["expense_count"], 0)
        self.assertEqual(empty_summary["total_amount"], 0.0)
        self.assertIsNone(empty_summary["min_amount"])
        self.assertIsNone(empty_summary["max_amount"])
        self.assertEqual(empty_summary["by_category"], [])

        self.db.add_expense(30.0, "Food", "2026-12-01")
        self.db.add_expense(20.0, "food", "2026-12-02")
        self.db.add_expense(50.0, "Bills", "2026-12-03")

        summary = self.db.summarize_expenses(start_date="2026-12-01", end_date="2026-12-03")
        self.assertEqual(summary["expense_count"], 3)
        self.assertEqual(summary["total_amount"], 100.0)
        self.assertEqual(summary["average_amount"], 33.33)
        self.assertEqual(summary["min_amount"], 20.0)
        self.assertEqual(summary["max_amount"], 50.0)
        self.assertEqual(len(summary["by_category"]), 2)
        self.assertEqual(summary["by_category"][0]["total_amount"], 50.0)
        self.assertEqual(summary["by_category"][0]["percentage"], 50.0)

    def test_edit_and_delete_expense(self) -> None:
        created = self.db.add_expense(
            amount=18.0,
            category="Food",
            date_str="2026-12-01",
            subcategory="Lunch",
            note="Sandwich",
        )
        updated = self.db.edit_expense(
            expense_id=created["id"],
            amount=22.5,
            category="Dining",
            date_str="2026-12-02",
            subcategory="",
            note="Updated lunch",
        )
        self.assertEqual(updated["amount"], 22.5)
        self.assertEqual(updated["category"], "Dining")
        self.assertEqual(updated["date"], "2026-12-02")
        self.assertEqual(updated["subcategory"], "")
        self.assertEqual(updated["note"], "Updated lunch")

        deleted = self.db.delete_expense(created["id"])
        self.assertEqual(deleted["id"], created["id"])
        self.assertIsNone(self.db.get_expense(created["id"]))

    def test_validation_errors(self) -> None:
        with self.assertRaises(ValueError):
            self.db.add_expense(amount=0, category="Food")
        with self.assertRaises(ValueError):
            self.db.add_expense(amount=-5, category="Food")
        with self.assertRaises(ValueError):
            self.db.add_expense(amount=True, category="Food")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            self.db.add_expense(amount=10, category="   ")
        with self.assertRaises(ValueError):
            self.db.add_expense(amount=10, category="Food", date_str="12-04-2026")
        with self.assertRaises(ValueError):
            self.db.list_expenses(start_date="2026-12-10", end_date="2026-12-01")
        with self.assertRaises(ValueError):
            self.db.edit_expense(expense_id=1)
        with self.assertRaises(ValueError):
            self.db.edit_expense(expense_id=9999, amount=10.0)
        with self.assertRaises(ValueError):
            self.db.delete_expense(expense_id=9999)


class FastMCPServerTests(unittest.IsolatedAsyncioTestCase):
    """End-to-end tests using FastMCP's in-memory Client."""

    async def asyncSetUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "express.db"
        self.db = ExpressDB(self.db_path)
        self.server = create_server(self.db)

    async def asyncTearDown(self) -> None:
        self.db.close()
        self.temp_dir.cleanup()

    async def test_tools_and_resources_registered(self) -> None:
        async with Client(self.server) as client:
            tools = {tool.name for tool in await client.list_tools()}
            resources = {str(res.uri) for res in await client.list_resources()}

        self.assertEqual(
            tools,
            {
                "add_expense",
                "list_expenses",
                "summarize_expenses",
                "edit_expense",
                "delete_expense",
                "get_credits",
            },
        )
        self.assertNotIn("roll_dice", tools)
        self.assertNotIn("add_numbers", tools)
        self.assertIn("expense://credits", resources)

    async def test_root_main_exports_new_server(self) -> None:
        async with Client(main.mcp) as client:
            tools = {tool.name for tool in await client.list_tools()}
        self.assertIn("add_expense", tools)
        self.assertNotIn("roll_dice", tools)

    async def test_full_mcp_workflow(self) -> None:
        async with Client(self.server) as client:
            added = (
                await client.call_tool(
                    "add_expense",
                    {
                        "amount": 15.75,
                        "category": "Food",
                        "date": "2026-12-04",
                        "subcategory": "Breakfast",
                        "note": "Dosa and tea",
                    },
                )
            ).data
            self.assertEqual(added["status"], "ok")
            expense_id = added["expense"]["id"]

            listed = (await client.call_tool("list_expenses", {"category": "food"})).data
            self.assertEqual(listed["count"], 1)
            self.assertEqual(listed["total_amount"], 15.75)

            edited = (
                await client.call_tool(
                    "edit_expense",
                    {"expense_id": expense_id, "amount": 20.0, "note": "Updated breakfast"},
                )
            ).data
            self.assertEqual(edited["expense"]["amount"], 20.0)
            self.assertEqual(edited["expense"]["note"], "Updated breakfast")

            summary = (await client.call_tool("summarize_expenses", {})).data
            self.assertEqual(summary["total_amount"], 20.0)
            self.assertEqual(summary["expense_count"], 1)

            deleted = (
                await client.call_tool("delete_expense", {"expense_id": expense_id})
            ).data
            self.assertEqual(deleted["deleted_expense"]["id"], expense_id)

            post_delete = (await client.call_tool("list_expenses", {})).data
            self.assertEqual(post_delete["count"], 0)

            credits_data = (await client.call_tool("get_credits", {})).data
            self.assertEqual(credits_data["author"], "Aravind")
            self.assertEqual(credits_data["database"]["name"], "ExpressDB")

            resource_contents = await client.read_resource("expense://credits")
            parsed_resource = json.loads(resource_contents[0].text)
            self.assertEqual(parsed_resource["author"], "Aravind")
            self.assertEqual(parsed_resource["database"]["engine"], "SQLite")

    async def test_mcp_tool_errors_surfaced_cleanly(self) -> None:
        async with Client(self.server) as client:
            with self.assertRaises(ToolError):
                await client.call_tool(
                    "add_expense", {"amount": -10, "category": "Food"}
                )
            with self.assertRaises(ToolError):
                await client.call_tool("delete_expense", {"expense_id": 404})


if __name__ == "__main__":
    unittest.main()
