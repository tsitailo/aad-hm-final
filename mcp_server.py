"""MCP Server для customer support: tools + resources + prompts.

Запуск: python mcp_server.py (stdio).
"""

from __future__ import annotations

import copy
import json
from datetime import datetime, timezone

from mcp.server.fastmcp import FastMCP

mcp = FastMCP(
    name="support_domain_server",
    instructions="Сервер customer support: тікети, клієнти, FAQ, шаблони відповідей.",
)

# Mock data. У production: PostgreSQL / CRM API.
_INITIAL_TICKETS = {
    "TKT-001": {"customer_id": "C-100", "subject": "Не списано платіж за вересень",
                "status": "open", "priority": "high", "category": "billing"},
    "TKT-002": {"customer_id": "C-101", "subject": "Пристрій не вмикається після оновлення прошивки",
                "status": "in_progress", "priority": "medium", "category": "tech"},
    "TKT-003": {"customer_id": "C-100", "subject": "Питання про зміну тарифу",
                "status": "resolved", "priority": "low", "category": "billing"},
    "TKT-004": {"customer_id": "C-102", "subject": "Помилка авторизації в застосунку",
                "status": "open", "priority": "high", "category": "tech"},
}
_INITIAL_CUSTOMERS = {
    "C-100": {"name": "Олег Петренко", "tier": "gold", "email": "oleh@example.com"},
    "C-101": {"name": "Марія Коваленко", "tier": "silver", "email": "maria@example.com"},
    "C-102": {"name": "Андрій Шевченко", "tier": "standard", "email": "andrii@example.com"},
}
TICKETS: dict = copy.deepcopy(_INITIAL_TICKETS)
CUSTOMERS: dict = copy.deepcopy(_INITIAL_CUSTOMERS)

VALID_STATUSES = {"open", "in_progress", "resolved", "closed"}
VALID_CATEGORIES = {"billing", "tech"}


def reset_data() -> None:
    """Повернути mock-дані до початкового стану (для тестів)."""
    TICKETS.clear()
    TICKETS.update(copy.deepcopy(_INITIAL_TICKETS))
    CUSTOMERS.clear()
    CUSTOMERS.update(copy.deepcopy(_INITIAL_CUSTOMERS))


def _json(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False)


# ── Tools ────────────────────────────────────────────────────────────────────

@mcp.tool()
def get_ticket(ticket_id: str) -> str:
    """Отримати тікет за ID.

    Args:
        ticket_id: Ідентифікатор тікета (формат TKT-XXX).
    Returns:
        JSON з деталями тікета або {"error": ...}, якщо тікета немає.
    """
    try:
        ticket = TICKETS.get(ticket_id.strip().upper())
        if not ticket:
            return _json({"error": f"Ticket {ticket_id} not found"})
        return _json({"id": ticket_id.strip().upper(), **ticket})
    except Exception as error:  # noqa: BLE001
        return _json({"error": f"get_ticket failed: {error}"})


@mcp.tool()
def update_ticket_status(ticket_id: str, new_status: str, reason: str = "") -> str:
    """Оновити статус тікета (РИЗИКОВА ДІЯ з побічним ефектом, потребує HITL approval у Завд. 4).

    Args:
        ticket_id: ID тікета (TKT-XXX).
        new_status: open | in_progress | resolved | closed.
        reason: Причина зміни (для аудиту).
    Returns:
        JSON з old_status/new_status або {"error": ...}.
    """
    try:
        tid = ticket_id.strip().upper()
        if tid not in TICKETS:
            return _json({"error": f"Ticket {ticket_id} not found"})
        if new_status not in VALID_STATUSES:
            return _json({"error": f"Invalid status. Valid: {sorted(VALID_STATUSES)}"})
        old = TICKETS[tid]["status"]
        TICKETS[tid]["status"] = new_status
        return _json({
            "updated": tid, "old_status": old, "new_status": new_status, "reason": reason,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })
    except Exception as error:  # noqa: BLE001
        return _json({"error": f"update_ticket_status failed: {error}"})


@mcp.tool()
def search_tickets(status: str = "", category: str = "", customer_id: str = "") -> str:
    """Знайти тікети за фільтрами. Порожній фільтр ігнорується.

    Args:
        status: open | in_progress | resolved | closed (необов'язково).
        category: billing | tech (необов'язково).
        customer_id: ID клієнта C-XXX (необов'язково).
    Returns:
        JSON {"count": N, "tickets": [...]} або {"error": ...} при невалідному фільтрі.
    """
    try:
        if status and status not in VALID_STATUSES:
            return _json({"error": f"Invalid status. Valid: {sorted(VALID_STATUSES)}"})
        if category and category not in VALID_CATEGORIES:
            return _json({"error": f"Invalid category. Valid: {sorted(VALID_CATEGORIES)}"})
        found = [
            {"id": tid, **t} for tid, t in TICKETS.items()
            if (not status or t["status"] == status)
            and (not category or t["category"] == category)
            and (not customer_id or t["customer_id"] == customer_id)
        ]
        return _json({"count": len(found), "tickets": found})
    except Exception as error:  # noqa: BLE001
        return _json({"error": f"search_tickets failed: {error}"})


@mcp.tool()
def get_customer(customer_id: str) -> str:
    """Отримати профіль клієнта (ім'я, рівень tier, email).

    Args:
        customer_id: ID клієнта (формат C-XXX).
    Returns:
        JSON профілю або {"error": ...}.
    """
    try:
        customer = CUSTOMERS.get(customer_id.strip().upper())
        if not customer:
            return _json({"error": f"Customer {customer_id} not found"})
        return _json({"id": customer_id.strip().upper(), **customer})
    except Exception as error:  # noqa: BLE001
        return _json({"error": f"get_customer failed: {error}"})


@mcp.tool()
def get_summary() -> str:
    """Зведення по всіх тікетах: кількість за статусами і категоріями. Лише читання.

    Returns:
        JSON {"total": N, "by_status": {...}, "by_category": {...}}.
    """
    by_status: dict[str, int] = {}
    by_category: dict[str, int] = {}
    for t in TICKETS.values():
        by_status[t["status"]] = by_status.get(t["status"], 0) + 1
        by_category[t["category"]] = by_category.get(t["category"], 0) + 1
    return _json({"total": len(TICKETS), "by_status": by_status, "by_category": by_category})


# ── Resources ────────────────────────────────────────────────────────────────

@mcp.resource("faq://general")
def faq_resource() -> str:
    """Загальний FAQ customer support (read-only довідник)."""
    faq = [
        {"q": "Як скинути пароль?", "a": "Сторінка входу, 'Забули пароль?', введіть email."},
        {"q": "Як повернути кошти?", "a": "Зверніться до billing-агента; повернення 3-5 днів."},
        {"q": "Час відповіді саппорту?", "a": "Gold до 1 год; Silver до 4 год; Standard до 24 год."},
    ]
    return json.dumps(faq, ensure_ascii=False)


@mcp.resource("ticket://{ticket_id}")
def ticket_resource(ticket_id: str) -> str:
    """Тікет як read-only ресурс за URI ticket://TKT-001."""
    ticket = TICKETS.get(ticket_id.strip().upper())
    if not ticket:
        return json.dumps({"error": f"Ticket {ticket_id} not found"}, ensure_ascii=False)
    return json.dumps({"id": ticket_id.strip().upper(), **ticket}, ensure_ascii=False)


# ── Prompts ──────────────────────────────────────────────────────────────────

@mcp.prompt()
def support_reply(customer_name: str, issue_summary: str, tone: str = "professional") -> str:
    """Шаблон ввічливої відповіді клієнту.

    Args:
        customer_name: Ім'я клієнта.
        issue_summary: Короткий опис проблеми.
        tone: professional | empathetic | concise.
    """
    tones = {
        "professional": "Сформулюй формальну, чітку відповідь",
        "empathetic": "Сформулюй теплу відповідь з визнанням труднощів клієнта",
        "concise": "Сформулюй коротку відповідь без зайвих фраз",
    }
    return (f"{tones.get(tone, tones['professional'])} клієнту {customer_name}. "
            f"Тема: {issue_summary}. Запропонуй наступний крок та строки.")


if __name__ == "__main__":
    mcp.run(transport="stdio")
