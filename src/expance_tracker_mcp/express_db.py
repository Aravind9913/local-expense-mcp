"""SQLite persistence layer (ExpressDB) for the Expense Tracker MCP server."""

from __future__ import annotations

import math
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Any

DEFAULT_DB_PATH = Path(__file__).resolve().parents[2] / "express.db"


class ExpressDB:
    """SQLite database manager for expense tracking."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        raw_path = db_path if db_path is not None else os.environ.get("EXPRESS_DB_PATH")
        if raw_path is None:
            resolved_path: str | Path = DEFAULT_DB_PATH
        elif str(raw_path) == ":memory:":
            resolved_path = ":memory:"
        else:
            resolved_path = Path(raw_path)

        self._memory_conn: sqlite3.Connection | None = None
        if resolved_path == ":memory:":
            self.db_path: str | Path = ":memory:"
            self._memory_conn = sqlite3.connect(":memory:")
            self._memory_conn.row_factory = sqlite3.Row
        else:
            path_obj = Path(resolved_path)
            path_obj.parent.mkdir(parents=True, exist_ok=True)
            self.db_path = path_obj

        self._initialize_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        if self._memory_conn is not None:
            with self._memory_conn:
                yield self._memory_conn
            return

        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def close(self) -> None:
        """Close an in-memory database connection if one is held open."""
        if self._memory_conn is not None:
            self._memory_conn.close()
            self._memory_conn = None

    def _initialize_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS expenses (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    date TEXT NOT NULL,
                    amount REAL NOT NULL CHECK (amount > 0),
                    category TEXT NOT NULL,
                    subcategory TEXT NOT NULL DEFAULT '',
                    note TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT (datetime('now')),
                    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_expenses_date ON expenses(date)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_expenses_category ON expenses(category)"
            )

    @staticmethod
    def _validate_date(value: str | None, *, default_today: bool = False) -> str | None:
        if value is None:
            return date.today().isoformat() if default_today else None
        cleaned = value.strip()
        try:
            return datetime.strptime(cleaned, "%Y-%m-%d").date().isoformat()
        except ValueError as exc:
            raise ValueError(
                f"Invalid date '{value}'. Expected YYYY-MM-DD format."
            ) from exc

    @staticmethod
    def _validate_amount(value: float) -> float:
        if isinstance(value, bool):
            raise ValueError("Amount must be a positive number.")
        try:
            numeric = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError("Amount must be a positive number.") from exc
        if not math.isfinite(numeric) or numeric <= 0:
            raise ValueError("Amount must be a positive finite number.")
        return numeric

    @staticmethod
    def _validate_category(value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Category cannot be empty.")
        return cleaned

    @staticmethod
    def _validate_date_range(
        start_date: str | None, end_date: str | None
    ) -> tuple[str | None, str | None]:
        parsed_start = ExpressDB._validate_date(start_date, default_today=False)
        parsed_end = ExpressDB._validate_date(end_date, default_today=False)
        if parsed_start and parsed_end and parsed_start > parsed_end:
            raise ValueError("start_date cannot be after end_date.")
        return parsed_start, parsed_end

    @staticmethod
    def _build_where_clause(
        start_date: str | None = None,
        end_date: str | None = None,
        category: str | None = None,
        subcategory: str | None = None,
    ) -> tuple[str, list[Any]]:
        clauses: list[str] = []
        params: list[Any] = []

        if start_date is not None:
            clauses.append("date >= ?")
            params.append(start_date)
        if end_date is not None:
            clauses.append("date <= ?")
            params.append(end_date)
        if category is not None and category.strip():
            clauses.append("LOWER(category) = LOWER(?)")
            params.append(category.strip())
        if subcategory is not None and subcategory.strip():
            clauses.append("LOWER(subcategory) = LOWER(?)")
            params.append(subcategory.strip())

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        return where_sql, params

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return dict(row)

    def get_expense(self, expense_id: int) -> dict[str, Any] | None:
        """Fetch a single expense by ID, or None if not found."""
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, date, amount, category, subcategory, note, created_at, updated_at
                FROM expenses
                WHERE id = ?
                """,
                (expense_id,),
            ).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def add_expense(
        self,
        amount: float,
        category: str,
        date_str: str | None = None,
        subcategory: str = "",
        note: str = "",
    ) -> dict[str, Any]:
        """Insert a new expense record and return it."""
        valid_amount = self._validate_amount(amount)
        valid_category = self._validate_category(category)
        valid_date = self._validate_date(date_str, default_today=True)
        clean_subcategory = subcategory.strip()
        clean_note = note.strip()

        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO expenses (date, amount, category, subcategory, note)
                VALUES (?, ?, ?, ?, ?)
                """,
                (valid_date, valid_amount, valid_category, clean_subcategory, clean_note),
            )
            expense_id = cursor.lastrowid
            row = conn.execute(
                """
                SELECT id, date, amount, category, subcategory, note, created_at, updated_at
                FROM expenses
                WHERE id = ?
                """,
                (expense_id,),
            ).fetchone()
        assert row is not None
        return self._row_to_dict(row)

    def list_expenses(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
        category: str | None = None,
        subcategory: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        """List expenses with optional filters and pagination."""
        if limit < 1 or limit > 500:
            raise ValueError("limit must be between 1 and 500.")
        if offset < 0:
            raise ValueError("offset cannot be negative.")

        parsed_start, parsed_end = self._validate_date_range(start_date, end_date)
        where_sql, params = self._build_where_clause(
            start_date=parsed_start,
            end_date=parsed_end,
            category=category,
            subcategory=subcategory,
        )

        with self._connect() as conn:
            stats_row = conn.execute(
                f"""
                SELECT COUNT(*) AS total_matching, COALESCE(SUM(amount), 0.0) AS total_amount
                FROM expenses
                {where_sql}
                """,
                params,
            ).fetchone()

            rows = conn.execute(
                f"""
                SELECT id, date, amount, category, subcategory, note, created_at, updated_at
                FROM expenses
                {where_sql}
                ORDER BY date DESC, id DESC
                LIMIT ? OFFSET ?
                """,
                [*params, limit, offset],
            ).fetchall()

        expenses = [self._row_to_dict(row) for row in rows]
        total_matching = int(stats_row["total_matching"]) if stats_row else 0
        total_amount = round(float(stats_row["total_amount"]), 2) if stats_row else 0.0

        return {
            "count": len(expenses),
            "total_matching": total_matching,
            "total_amount": total_amount,
            "expenses": expenses,
        }

    def summarize_expenses(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
        category: str | None = None,
    ) -> dict[str, Any]:
        """Return expense totals and a per-category breakdown."""
        parsed_start, parsed_end = self._validate_date_range(start_date, end_date)
        where_sql, params = self._build_where_clause(
            start_date=parsed_start,
            end_date=parsed_end,
            category=category,
        )

        with self._connect() as conn:
            overall = conn.execute(
                f"""
                SELECT
                    COUNT(*) AS expense_count,
                    COALESCE(SUM(amount), 0.0) AS total_amount,
                    AVG(amount) AS average_amount,
                    MIN(amount) AS min_amount,
                    MAX(amount) AS max_amount
                FROM expenses
                {where_sql}
                """,
                params,
            ).fetchone()

            category_rows = conn.execute(
                f"""
                SELECT
                    MIN(category) AS category,
                    COUNT(*) AS count,
                    COALESCE(SUM(amount), 0.0) AS total_amount
                FROM expenses
                {where_sql}
                GROUP BY LOWER(category)
                ORDER BY total_amount DESC, category ASC
                """,
                params,
            ).fetchall()

        expense_count = int(overall["expense_count"]) if overall else 0
        total_amount = round(float(overall["total_amount"]), 2) if overall else 0.0
        average_amount = (
            round(float(overall["average_amount"]), 2)
            if overall and overall["average_amount"] is not None
            else 0.0
        )
        min_amount = (
            round(float(overall["min_amount"]), 2)
            if overall and overall["min_amount"] is not None
            else None
        )
        max_amount = (
            round(float(overall["max_amount"]), 2)
            if overall and overall["max_amount"] is not None
            else None
        )

        by_category: list[dict[str, Any]] = []
        for row in category_rows:
            cat_total = round(float(row["total_amount"]), 2)
            percentage = (
                round((float(row["total_amount"]) / float(overall["total_amount"])) * 100, 2)
                if overall and overall["total_amount"]
                else 0.0
            )
            by_category.append(
                {
                    "category": row["category"],
                    "count": int(row["count"]),
                    "total_amount": cat_total,
                    "percentage": percentage,
                }
            )

        return {
            "expense_count": expense_count,
            "total_amount": total_amount,
            "average_amount": average_amount,
            "min_amount": min_amount,
            "max_amount": max_amount,
            "by_category": by_category,
            "filters": {
                "start_date": parsed_start,
                "end_date": parsed_end,
                "category": category.strip() if category and category.strip() else None,
            },
        }

    def edit_expense(
        self,
        expense_id: int,
        amount: float | None = None,
        category: str | None = None,
        date_str: str | None = None,
        subcategory: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        """Update one or more fields of an existing expense by ID."""
        updates: list[str] = []
        params: list[Any] = []

        if amount is not None:
            updates.append("amount = ?")
            params.append(self._validate_amount(amount))
        if category is not None:
            updates.append("category = ?")
            params.append(self._validate_category(category))
        if date_str is not None:
            updates.append("date = ?")
            params.append(self._validate_date(date_str, default_today=False))
        if subcategory is not None:
            updates.append("subcategory = ?")
            params.append(subcategory.strip())
        if note is not None:
            updates.append("note = ?")
            params.append(note.strip())

        if not updates:
            raise ValueError(
                "Provide at least one field to update (amount, category, date, subcategory, or note)."
            )

        updates.append("updated_at = datetime('now')")
        params.append(expense_id)

        with self._connect() as conn:
            cursor = conn.execute(
                f"UPDATE expenses SET {', '.join(updates)} WHERE id = ?",
                params,
            )
            if cursor.rowcount == 0:
                raise ValueError(f"Expense with id {expense_id} not found.")
            row = conn.execute(
                """
                SELECT id, date, amount, category, subcategory, note, created_at, updated_at
                FROM expenses
                WHERE id = ?
                """,
                (expense_id,),
            ).fetchone()

        assert row is not None
        return self._row_to_dict(row)

    def delete_expense(self, expense_id: int) -> dict[str, Any]:
        """Delete an expense by ID and return the deleted record."""
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, date, amount, category, subcategory, note, created_at, updated_at
                FROM expenses
                WHERE id = ?
                """,
                (expense_id,),
            ).fetchone()
            if row is None:
                raise ValueError(f"Expense with id {expense_id} not found.")
            conn.execute("DELETE FROM expenses WHERE id = ?", (expense_id,))

        return self._row_to_dict(row)
