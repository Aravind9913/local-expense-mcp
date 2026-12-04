"""FastMCP server exposing Expense Tracker tools backed by ExpressDB (SQLite)."""

from __future__ import annotations

import importlib.metadata
from typing import Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

from expance_tracker_mcp.express_db import ExpressDB

PACKAGE_NAME = "expance-tracker-mcp"
DEFAULT_AUTHOR = "Aravind"
DEFAULT_EMAIL = "aravindsrksrk1399@gmail.com"
DEFAULT_VERSION = "0.1.0"


def _build_credits_payload(database: ExpressDB) -> dict[str, Any]:
    version = DEFAULT_VERSION
    author = DEFAULT_AUTHOR
    email = DEFAULT_EMAIL

    try:
        meta = importlib.metadata.metadata(PACKAGE_NAME)
        version = meta.get("Version") or version
        raw_author_email = meta.get("Author-email") or ""
        if "<" in raw_author_email and ">" in raw_author_email:
            name_part, email_part = raw_author_email.split("<", 1)
            author = name_part.strip() or author
            email = email_part.rstrip(">").strip() or email
        elif meta.get("Author"):
            author = meta["Author"].strip()
    except importlib.metadata.PackageNotFoundError:
        pass

    return {
        "project": "Expense Tracker MCP",
        "package": PACKAGE_NAME,
        "version": version,
        "author": author,
        "email": email,
        "database": {
            "name": "ExpressDB",
            "engine": "SQLite",
            "path": str(database.db_path),
        },
        "framework": f"FastMCP {importlib.metadata.version('fastmcp')}",
        "tools": [
            "add_expense",
            "list_expenses",
            "summarize_expenses",
            "edit_expense",
            "delete_expense",
            "get_credits",
        ],
    }


def create_server(db: ExpressDB | None = None) -> FastMCP:
    """Create and configure the Expense Tracker FastMCP server instance."""
    database = db or ExpressDB()

    server = FastMCP(
        name="Expense Tracker",
        instructions=(
            "Manage personal expenses stored in SQLite (ExpressDB). "
            "Use YYYY-MM-DD format for dates. "
            "Use list_expenses to inspect records and retrieve an expense_id before editing or deleting."
        ),
    )

    @server.tool
    def add_expense(
        amount: float,
        category: str,
        date: str | None = None,
        subcategory: str = "",
        note: str = "",
    ) -> dict[str, Any]:
        """Add a new expense to ExpressDB.

        Args:
            amount: Positive expense amount.
            category: Expense category (e.g., Food, Transport, Bills).
            date: Expense date in YYYY-MM-DD format (defaults to today).
            subcategory: Optional subcategory (e.g., Groceries, Coffee).
            note: Optional description or memo.
        """
        try:
            expense = database.add_expense(
                amount=amount,
                category=category,
                date_str=date,
                subcategory=subcategory,
                note=note,
            )
        except ValueError as exc:
            raise ToolError(str(exc)) from exc

        return {
            "status": "ok",
            "message": f"Added expense #{expense['id']} ({expense['category']}: {expense['amount']}).",
            "expense": expense,
        }

    @server.tool
    def list_expenses(
        start_date: str | None = None,
        end_date: str | None = None,
        category: str | None = None,
        subcategory: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        """List expenses from ExpressDB, ordered newest first.

        Args:
            start_date: Optional inclusive start date filter (YYYY-MM-DD).
            end_date: Optional inclusive end date filter (YYYY-MM-DD).
            category: Optional case-insensitive category filter.
            subcategory: Optional case-insensitive subcategory filter.
            limit: Maximum number of records to return (1-500, default 50).
            offset: Number of records to skip for pagination (default 0).
        """
        try:
            return database.list_expenses(
                start_date=start_date,
                end_date=end_date,
                category=category,
                subcategory=subcategory,
                limit=limit,
                offset=offset,
            )
        except ValueError as exc:
            raise ToolError(str(exc)) from exc

    @server.tool
    def summarize_expenses(
        start_date: str | None = None,
        end_date: str | None = None,
        category: str | None = None,
    ) -> dict[str, Any]:
        """Summarize total spending and category breakdown from ExpressDB.

        Args:
            start_date: Optional inclusive start date filter (YYYY-MM-DD).
            end_date: Optional inclusive end date filter (YYYY-MM-DD).
            category: Optional case-insensitive category filter.
        """
        try:
            return database.summarize_expenses(
                start_date=start_date,
                end_date=end_date,
                category=category,
            )
        except ValueError as exc:
            raise ToolError(str(exc)) from exc

    @server.tool
    def edit_expense(
        expense_id: int,
        amount: float | None = None,
        category: str | None = None,
        date: str | None = None,
        subcategory: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        """Edit one or more fields of an existing expense by ID.

        Args:
            expense_id: ID of the expense to update.
            amount: New positive expense amount (optional).
            category: New category name (optional).
            date: New date in YYYY-MM-DD format (optional).
            subcategory: New subcategory (optional, pass empty string to clear).
            note: New note/memo (optional, pass empty string to clear).
        """
        try:
            updated = database.edit_expense(
                expense_id=expense_id,
                amount=amount,
                category=category,
                date_str=date,
                subcategory=subcategory,
                note=note,
            )
        except ValueError as exc:
            raise ToolError(str(exc)) from exc

        return {
            "status": "ok",
            "message": f"Updated expense #{updated['id']}.",
            "expense": updated,
        }

    @server.tool
    def delete_expense(expense_id: int) -> dict[str, Any]:
        """Delete an expense by ID from ExpressDB.

        Args:
            expense_id: ID of the expense to remove.
        """
        try:
            deleted = database.delete_expense(expense_id=expense_id)
        except ValueError as exc:
            raise ToolError(str(exc)) from exc

        return {
            "status": "ok",
            "message": f"Deleted expense #{deleted['id']} ({deleted['category']}: {deleted['amount']}).",
            "deleted_expense": deleted,
        }

    @server.tool
    def get_credits() -> dict[str, Any]:
        """Return author and project credits for the Expense Tracker MCP server."""
        return _build_credits_payload(database)

    @server.resource("expense://credits", mime_type="application/json")
    def credits_resource() -> dict[str, Any]:
        """Author and project credits for the Expense Tracker MCP server."""
        return _build_credits_payload(database)

    return server


mcp = create_server()


def main() -> None:
    """Run the Expense Tracker MCP server."""
    mcp.run()
