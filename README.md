# 💸 Expense Tracker MCP

![Python](https://img.shields.io/badge/Python-3.15%2B-3776AB?logo=python&logoColor=white)
![FastMCP](https://img.shields.io/badge/FastMCP-4.2.6%2B-00A67E)
![SQLite](https://img.shields.io/badge/Database-SQLite%20(ExpressDB)-003B57?logo=sqlite&logoColor=white)
![Transport](https://img.shields.io/badge/MCP%20Transport-stdio-blueviolet)

A self-built, local **Model Context Protocol (MCP)** server powered by **FastMCP** and **SQLite (`ExpressDB`)**. Connect it directly to **Claude Desktop** (or any MCP client) to add, search, summarize, edit, and delete personal expenses in plain English — with all data stored privately on your own machine.

---

## ✨ Why This Project

This project started as a minimal FastMCP starter server (`roll_dice` and `add_numbers`) and was rebuilt from the ground up into a real, persistent local-first MCP server:

- **100% Local & Private** — Expenses live in a local SQLite database (`express.db`) on your machine, excluded from Git via `.gitignore`.
- **Zero Extra Database Setup** — Uses Python's built-in `sqlite3` module; no external DB server or extra driver required.
- **Full CRUD + Analytics** — Supports adding, filtering, summarizing by category, editing, deleting, and inspecting project credits.
- **Claude Desktop Ready** — Resolves `src/` imports and `express.db` paths safely regardless of what working directory the MCP host uses.

---

## 🏗️ Architecture & Approach

The codebase separates database persistence, MCP tool bindings, and the runnable entrypoint into three clean layers:

```mermaid
flowchart LR
    U["User in Claude Desktop (Chat Mode)"] --> C["Claude Desktop (MCP Host)"]
    C <-->|"JSON-RPC over stdio"| S["FastMCP Server (server.py)"]
    M["Entrypoint (main.py)"] --> S
    S --> D["ExpressDB Layer (express_db.py)"]
    D <-->|"Parameterized SQL"| DB[("SQLite express.db")]
```

1. **Persistence Layer — `ExpressDB` ([`express_db.py`](src/expance_tracker_mcp/express_db.py))**
   - Auto-creates `express.db` (or the path in `EXPRESS_DB_PATH`) with schema and indexes on startup.
   - Validates positive finite `amount`, strict `YYYY-MM-DD` dates, non-empty `category`, and valid `start_date <= end_date` ranges.
   - Uses parameterized SQL queries and explicit connection cleanup on every operation.
2. **MCP Server Layer ([`server.py`](src/expance_tracker_mcp/server.py))**
   - Builds `FastMCP("Expense Tracker")` via `create_server(db=None)` for clean test isolation and exports a default `mcp` instance.
   - Converts validation and lookup `ValueError`s into clean MCP `ToolError` messages so the AI client understands how to recover.
3. **Portable Entrypoint ([`main.py`](main.py))**
   - Adds `src/` to `sys.path` and re-exports `mcp`, `main`, `create_server`, and `ExpressDB`.
   - Works identically whether invoked via `uv run main.py`, `uv run fastmcp run main.py`, or `uv run fastmcp install claude-desktop main.py`.

---

## 🧰 MCP Tools & Resources

| Capability | Name | Type | Parameters | What It Does |
| :--- | :--- | :--- | :--- | :--- |
| **Add Expense** | `add_expense` | Tool | `amount`, `category`, `date?`, `subcategory?`, `note?` | Inserts a new expense (defaults `date` to today) |
| **List Expenses** | `list_expenses` | Tool | `start_date?`, `end_date?`, `category?`, `subcategory?`, `limit?`, `offset?` | Lists newest-first expenses with matching count & total |
| **Summarize** | `summarize_expenses` | Tool | `start_date?`, `end_date?`, `category?` | Returns total, count, avg/min/max, and category breakdown (%) |
| **Edit Expense** | `edit_expense` | Tool | `expense_id`, `amount?`, `category?`, `date?`, `subcategory?`, `note?` | Updates selected fields of an existing record |
| **Delete Expense** | `delete_expense` | Tool | `expense_id` | Deletes a record by ID and returns the deleted entry |
| **Credits** | `get_credits` | Tool | — | Returns project, author, framework, and DB metadata |
| **Credits URI** | `expense://credits` | Resource | — | Exposes the same credits payload as `application/json` |

<details>
<summary><strong>Example <code>summarize_expenses</code> JSON response</strong></summary>

```json
{
  "expense_count": 2,
  "total_amount": 376.0,
  "average_amount": 188.0,
  "min_amount": 120.0,
  "max_amount": 256.0,
  "by_category": [
    {
      "category": "Transport",
      "count": 1,
      "total_amount": 256.0,
      "percentage": 68.09
    },
    {
      "category": "Food",
      "count": 1,
      "total_amount": 120.0,
      "percentage": 31.91
    }
  ],
  "filters": {
    "start_date": null,
    "end_date": null,
    "category": null
  }
}
```

</details>

---

## 🗄️ SQLite Schema (`express.db`)

`ExpressDB` initializes the `expenses` table with indexes on `date` and `category`:

```sql
CREATE TABLE IF NOT EXISTS expenses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL,
    amount REAL NOT NULL CHECK (amount > 0),
    category TEXT NOT NULL,
    subcategory TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
```

Set `EXPRESS_DB_PATH` if you want to store the SQLite file in a custom location.

---

## 🚀 Quick Start (Local)

### Prerequisites
- **Python 3.15+**
- **[`uv`](https://docs.astral.sh/uv/)**

### 1. Clone & Install
```powershell
git clone https://github.com/<your-username>/<your-repo-name>.git
cd "Expance tracker MCP"
uv sync
```

### 2. Inspect or Run the Server
Verify the registered tools and resources:
```powershell
uv run fastmcp inspect main.py
```

Run the MCP server locally over `stdio`:
```powershell
uv run main.py
```
*(Or via FastMCP CLI: `uv run fastmcp run main.py`)*

---

## 🖥️ Connect to Claude Desktop

Register the server automatically in Claude Desktop's config:
```powershell
uv run fastmcp install claude-desktop main.py
```

Then:
1. **Fully quit and reopen Claude Desktop** (on Windows, clicking `X` minimizes to the tray — quit from the system tray `^` icon or `Stop-Process -Name claude -Force` in PowerShell so Claude reloads its MCP servers).
2. Switch to **Chat** mode (not Cowork) and check **`+` → Connectors** to make sure **Expense Tracker** is enabled.
3. Try chatting naturally:
   - *"My car bill is 256, add it to my expenses."*
   - *"Add 120 for Food, subcategory Groceries, note weekly vegetables."*
   - *"List all my expenses."*
   - *"Summarize my expenses by category."*
   - *"Edit expense #1 and change the amount to 300."*
   - *"Delete expense #1."*
   - *"Show the credits for this Expense Tracker MCP."*

---

## 🧪 Running Tests

Run the unit and end-to-end in-memory FastMCP `Client` tests:
```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

---

## 📁 Project Structure

```text
.
├── main.py                              # Portable MCP server entrypoint
├── pyproject.toml                       # Package config & FastMCP dependency
├── uv.lock                              # Locked dependency graph
├── src/
│   └── expance_tracker_mcp/
│       ├── __init__.py                  # Public exports
│       ├── express_db.py                # ExpressDB SQLite persistence & validation
│       └── server.py                    # FastMCP tools & credits resource
└── tests/
    └── test_expense_tracker.py          # ExpressDB unit + FastMCP Client tests
```

---

## 👤 Author

**Aravind** — `aravindsrksrk1399@gmail.com`
