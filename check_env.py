import asyncio
import os

from dotenv import load_dotenv

load_dotenv()

# MCP
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("test")


@mcp.tool()
def ping() -> str:
    """Ping."""
    return "pong"


tools = asyncio.run(mcp.list_tools())
print(f"MCP:{len(tools)} tool(s) registered")

# LangGraph
from langgraph.graph import StateGraph, START, END  # noqa: F401
from langgraph.checkpoint.sqlite import SqliteSaver  # noqa: F401
from langgraph.types import interrupt, Command  # noqa: F401

print("LangGraph + SqliteSaver + interrupt: OK")

# ChromaDB
import chromadb

chromadb.PersistentClient(path="./chroma_db")
print("ChromaDB: OK")

# Env (names only, never values)
for name in ("OPENAI_API_KEY", "OPENAI_MODEL", "LANGSMITH_API_KEY"):
    print(f"{name}: {'set' if os.getenv(name) else 'MISSING'}")
