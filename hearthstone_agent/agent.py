from __future__ import annotations

import json
import os
import re
import sys
from contextlib import AsyncExitStack
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from openai import AsyncOpenAI

from .config import Settings
from .prompts import SYSTEM_PROMPT


MECHANIC_TERMS = {
    "CHARGE": ("冲锋", "charge"),
    "TAUNT": ("嘲讽", "taunt"),
    "RUSH": ("突袭", "rush"),
    "BATTLECRY": ("战吼", "battlecry"),
    "DEATHRATTLE": ("亡语", "deathrattle"),
    "DIVINE_SHIELD": ("圣盾", "divine shield"),
    "LIFESTEAL": ("吸血", "lifesteal"),
    "WINDFURY": ("风怒", "windfury"),
    "STEALTH": ("潜行", "stealth"),
    "POISONOUS": ("剧毒", "poisonous"),
}


def infer_hard_constraints(user_text: str) -> dict[str, str]:
    """Extract constraints that must never be left to fuzzy model interpretation."""
    text = user_text.casefold()
    constraints: dict[str, str] = {}

    if "标准" in text or re.search(r"\bstandard\b", text):
        constraints["game_format"] = "STANDARD"
    elif "狂野" in text or re.search(r"\bwild\b", text):
        constraints["game_format"] = "WILD"

    exact_mechanic_request = any(
        marker in text
        for marker in ("关键词", "关键字", "具有", "拥有", "keyword", "cards with", "minions with")
    )
    if exact_mechanic_request:
        for mechanic, terms in MECHANIC_TERMS.items():
            if any(term in text for term in terms):
                constraints["mechanic"] = mechanic
                break

    return constraints


class HearthstoneAgent:
    """A small, framework-free Responses API tool-calling loop."""

    def __init__(self, settings: Settings):
        settings.validate()
        self.settings = settings
        self.client = AsyncOpenAI(api_key=settings.api_key, base_url=settings.base_url)
        self._stack = AsyncExitStack()
        self._session: ClientSession | None = None
        self._tools: list[dict[str, Any]] = []
        self._history: list[dict[str, str]] = []
        self._active_constraints: dict[str, str] = {}

    async def __aenter__(self) -> "HearthstoneAgent":
        server = StdioServerParameters(
            command=sys.executable,
            args=["-m", "hearthstone_agent.mcp_server"],
            env=os.environ.copy(),
        )
        read_stream, write_stream = await self._stack.enter_async_context(stdio_client(server))
        self._session = await self._stack.enter_async_context(ClientSession(read_stream, write_stream))
        await self._session.initialize()
        listed = await self._session.list_tools()
        self._tools = [
            {
                "type": "function",
                "name": tool.name,
                "description": tool.description or "",
                "parameters": tool.inputSchema,
                "strict": False,
            }
            for tool in listed.tools
        ]
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        await self._stack.aclose()

    async def _call_tool(self, name: str, arguments: str) -> str:
        if self._session is None:
            raise RuntimeError("Agent has not been started")
        try:
            parsed = json.loads(arguments or "{}")
            if name == "search_cards":
                parsed.update(self._active_constraints)
            elif name == "get_card" and "game_format" in self._active_constraints:
                parsed["game_format"] = self._active_constraints["game_format"]
            result = await self._session.call_tool(name, parsed)
            structured = getattr(result, "structuredContent", None)
            if structured is None:
                structured = getattr(result, "structured_content", None)
            if structured is not None:
                return json.dumps(structured, ensure_ascii=False, default=str)

            blocks: list[Any] = []
            for block in result.content:
                if hasattr(block, "text"):
                    blocks.append(block.text)
                elif hasattr(block, "model_dump"):
                    blocks.append(block.model_dump(exclude_none=True))
                else:
                    blocks.append(str(block))
            return json.dumps(
                {
                    "is_error": bool(
                        getattr(result, "isError", getattr(result, "is_error", False))
                    ),
                    "content": blocks,
                },
                ensure_ascii=False,
                default=str,
            )
        except Exception as exc:  # Return tool errors to the model so it can recover.
            return json.dumps(
                {"is_error": True, "error": f"{type(exc).__name__}: {exc}"},
                ensure_ascii=False,
            )

    async def ask(self, user_text: str) -> str:
        user_text = user_text.strip()
        if not user_text:
            return ""

        self._active_constraints = infer_hard_constraints(user_text)
        conversation = self._history[-self.settings.history_messages :]
        input_items: list[Any] = [*conversation, {"role": "user", "content": user_text}]

        for _ in range(self.settings.max_tool_rounds):
            response = await self.client.responses.create(
                model=self.settings.model,
                instructions=SYSTEM_PROMPT,
                input=input_items,
                tools=self._tools,
                reasoning={"effort": self.settings.reasoning_effort},
            )

            output_items = [item.model_dump(exclude_none=True) for item in response.output]
            input_items.extend(output_items)
            calls = [item for item in response.output if item.type == "function_call"]
            if not calls:
                answer = response.output_text.strip()
                if not answer:
                    answer = "I could not produce a final answer. Please try rephrasing the card description."
                self._history.extend(
                    [
                        {"role": "user", "content": user_text},
                        {"role": "assistant", "content": answer},
                    ]
                )
                return answer

            for call in calls:
                tool_output = await self._call_tool(call.name, call.arguments)
                input_items.append(
                    {
                        "type": "function_call_output",
                        "call_id": call.call_id,
                        "output": tool_output,
                    }
                )

        raise RuntimeError(
            f"The model exceeded {self.settings.max_tool_rounds} tool rounds without a final answer."
        )

    def clear_history(self) -> None:
        self._history.clear()

