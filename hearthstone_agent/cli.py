from __future__ import annotations

import asyncio

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.prompt import Prompt

from .agent import HearthstoneAgent
from .config import Settings


console = Console()


async def run() -> None:
    settings = Settings.from_env()
    try:
        settings.validate()
    except ValueError as exc:
        console.print(f"[bold red]Configuration error:[/] {exc}")
        return

    console.print(
        Panel.fit(
            "[bold cyan]炉石传说卡牌搜索器[/]\n"
            "描述一张卡、输入卡名，或询问卡牌相关问题。\n"
            "输入 [bold]/clear[/] 清空对话，[bold]/quit[/] 退出。",
            border_style="cyan",
        )
    )

    try:
        async with HearthstoneAgent(settings) as agent:
            while True:
                user_text = Prompt.ask("\n[bold green]你[/]").strip()
                command = user_text.casefold()
                if command in {"/quit", "/exit", "quit", "exit"}:
                    break
                if command == "/clear":
                    agent.clear_history()
                    console.print("[dim]对话历史已清空。[/]")
                    continue
                if not user_text:
                    continue

                try:
                    with console.status("[cyan]正在搜索卡牌…[/]", spinner="dots"):
                        answer = await agent.ask(user_text)
                    console.print("\n[bold cyan]卡牌专家[/]")
                    console.print(Markdown(answer))
                except Exception as exc:
                    console.print(f"[bold red]请求失败:[/] {type(exc).__name__}: {exc}")
    except KeyboardInterrupt:
        pass

    console.print("[dim]再见，祝你包包出橙！[/]")


def main() -> None:
    asyncio.run(run())


if __name__ == "__main__":
    main()

