# web_tools.py
import os
import json
from typing import Any, Dict

# NOTE:
# - This module MUST NOT import or initialize the OpenAI SDK.
# - Tools use plain HTTP via 'requests' and only if TAVILY_API_KEY is present.

TAVILY_ENDPOINT = os.getenv("TAVILY_ENDPOINT", "https://api.tavily.com/search").rstrip("/")

def ensure_web_ready() -> bool:
    """Return True if web tools can run; False otherwise."""
    return bool(os.getenv("TAVILY_API_KEY", ""))

# OpenAI function-calling tool specs (pure data; safe to import anywhere)
OPENAI_TOOLS_SPEC = [
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "Search the web via Tavily; returns a short answer and sources.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "User query"},
                    "max_results": {"type": "integer", "default": 5, "minimum": 1, "maximum": 10},
                    "search_depth": {"type": "string", "enum": ["basic", "advanced"], "default": "basic"}
                },
                "required": ["query"]
            }
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_fetch",
            "description": "Fetch raw text content from a URL for quick reference.",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string"},
                    "max_chars": {"type": "integer", "default": 2000, "minimum": 200, "maximum": 8000}
                },
                "required": ["url"]
            }
        },
    },
]

def _post(url: str, headers: Dict[str, str], payload: Dict[str, Any], timeout: int = 10) -> Dict[str, Any]:
    try:
        import requests  # local import to avoid hard dependency at import-time
        r = requests.post(url, headers=headers, json=payload, timeout=timeout)
        if r.status_code != 200:
            return {"error": f"HTTP {r.status_code}", "detail": r.text[:300]}
        return r.json()
    except Exception as e:
        return {"error": f"request_failed: {str(e)}"}

def _get(url: str, headers: Dict[str, str] | None = None, timeout: int = 10) -> Dict[str, Any]:
    try:
        import requests  # local import
        r = requests.get(url, headers=headers or {}, timeout=timeout)
        if r.status_code != 200:
            return {"error": f"HTTP {r.status_code}", "detail": r.text[:300]}
        # Best-effort text extraction without heavy libs
        text = r.text or ""
        return {"url": url, "text": text[:8000]}
    except Exception as e:
        return {"error": f"request_failed: {str(e)}"}

def call_tool(name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    """Dispatch tool calls made by the LLM."""
    if name == "web_search":
        api_key = os.getenv("TAVILY_API_KEY", "")
        if not api_key:
            return {"error": "TAVILY_API_KEY not set"}
        query = (args or {}).get("query", "")
        max_results = int((args or {}).get("max_results", 5))
        search_depth = (args or {}).get("search_depth", "basic")
        payload = {
            "api_key": api_key,
            "query": query,
            "include_answer": True,
            "max_results": max(1, min(10, max_results)),
            "search_depth": search_depth if search_depth in ("basic", "advanced") else "basic",
        }
        headers = {"Content-Type": "application/json"}
        data = _post(TAVILY_ENDPOINT, headers, payload, timeout=12)
        # Return a compact shape to the model
        return {
            "answer": data.get("answer"),
            "results": [
                {"title": item.get("title"), "url": item.get("url")}
                for item in (data.get("results") or [])[:payload["max_results"]]
            ],
            "error": data.get("error"),
        }

    if name == "web_fetch":
        url = (args or {}).get("url", "")
        max_chars = int((args or {}).get("max_chars", 2000))
        out = _get(url, headers={"User-Agent": "FocusGroupBot/1.0"}, timeout=10)
        if "text" in out:
            out["text"] = (out["text"] or "")[:max(200, min(8000, max_chars))]
        return out

    return {"error": f"Unknown tool: {name}"}
