"""Unit tests для MCP Server. Запуск: python test_mcp_server.py (або pytest)."""

import asyncio
import json

import pytest

import mcp_server
from mcp_server import mcp


async def call_tool(name: str, args: dict) -> dict:
    result = await mcp.call_tool(name, args)
    blocks = result[0] if isinstance(result, tuple) else result
    return json.loads(blocks[0].text)


@pytest.fixture(autouse=True)
def _reset():
    mcp_server.reset_data()
    yield
    mcp_server.reset_data()


@pytest.mark.asyncio
async def test_list_tools():
    names = {t.name for t in await mcp.list_tools()}
    assert {"get_ticket", "update_ticket_status", "search_tickets", "get_customer", "get_summary"} <= names


@pytest.mark.asyncio
async def test_get_ticket_found():
    data = await call_tool("get_ticket", {"ticket_id": "TKT-001"})
    assert data["id"] == "TKT-001" and "subject" in data


@pytest.mark.asyncio
async def test_get_ticket_not_found():
    assert "error" in await call_tool("get_ticket", {"ticket_id": "TKT-999"})


@pytest.mark.asyncio
async def test_update_status_valid():
    data = await call_tool("update_ticket_status",
                           {"ticket_id": "TKT-001", "new_status": "in_progress", "reason": "unit test"})
    assert data["updated"] == "TKT-001" and data["old_status"] == "open"
    assert (await call_tool("get_ticket", {"ticket_id": "TKT-001"}))["status"] == "in_progress"


@pytest.mark.asyncio
async def test_update_status_invalid():
    data = await call_tool("update_ticket_status", {"ticket_id": "TKT-001", "new_status": "BOGUS"})
    assert "error" in data
    assert (await call_tool("get_ticket", {"ticket_id": "TKT-001"}))["status"] == "open"


@pytest.mark.asyncio
async def test_update_status_unknown_ticket():
    assert "error" in await call_tool("update_ticket_status", {"ticket_id": "TKT-999", "new_status": "closed"})


@pytest.mark.asyncio
async def test_search_tickets_filters():
    data = await call_tool("search_tickets", {"status": "open", "category": "billing"})
    assert data["count"] == 1 and data["tickets"][0]["id"] == "TKT-001"
    assert (await call_tool("search_tickets", {"customer_id": "C-100"}))["count"] == 2
    assert "error" in await call_tool("search_tickets", {"status": "nope"})


@pytest.mark.asyncio
async def test_get_customer():
    data = await call_tool("get_customer", {"customer_id": "C-100"})
    assert data["tier"] == "gold"
    assert "error" in await call_tool("get_customer", {"customer_id": "C-999"})


@pytest.mark.asyncio
async def test_get_summary():
    data = await call_tool("get_summary", {})
    assert data["total"] == 4 and data["by_status"]["open"] == 2


@pytest.mark.asyncio
async def test_resources():
    uris = {str(r.uri) for r in await mcp.list_resources()}
    assert "faq://general" in uris
    templates = {t.uriTemplate for t in await mcp.list_resource_templates()}
    assert "ticket://{ticket_id}" in templates


@pytest.mark.asyncio
async def test_read_resource():
    contents = list(await mcp.read_resource("ticket://TKT-002"))
    assert json.loads(contents[0].content)["customer_id"] == "C-101"


@pytest.mark.asyncio
async def test_prompts():
    assert "support_reply" in [p.name for p in await mcp.list_prompts()]
    result = await mcp.get_prompt("support_reply",
                                  {"customer_name": "Олег", "issue_summary": "платіж", "tone": "concise"})
    assert "Олег" in result.messages[0].content.text


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v", "-p", "no:cacheprovider"]))
