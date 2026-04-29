"""Conversational CLI for the HomoDeus agent.

Usage:
    python -m homodeus.cli

Loads `.env` (via `homodeus.config`), constructs a `HomoDeusAgent` with
`system_prompt_v2.txt`, and runs a REPL until the user types `exit` /
`quit` / `sair` or hits Ctrl+C / EOF.
"""
from __future__ import annotations

from pathlib import Path

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel

from . import config
from .agent.runner import HomoDeusAgent

PROMPT_FILE = "system_prompt_v2.txt"


def main() -> None:
    console = Console()

    prompt_path = config.PROJECT_ROOT / PROMPT_FILE
    if not prompt_path.exists():
        console.print(f"[red]Prompt file not found: {prompt_path}[/red]")
        return

    agent = HomoDeusAgent(system_prompt_path=str(prompt_path))

    console.print(
        Panel.fit(
            f"[bold]HomoDeus Agent[/bold]\n"
            f"Modelo: {agent.model}\n"
            f"Prompt hash: {agent.prompt_hash}\n"
            f"Digite 'exit', 'quit' ou 'sair' (ou Ctrl+C) para sair.",
            border_style="cyan",
        )
    )

    while True:
        try:
            user_input = console.input("\n[bold cyan]Tu[/bold cyan]: ").strip()
        except (KeyboardInterrupt, EOFError):
            console.print("\n[dim]Adeus.[/dim]")
            break

        if user_input.lower() in {"exit", "quit", "sair"}:
            console.print("[dim]Adeus.[/dim]")
            break
        if not user_input:
            continue

        with console.status("[dim]A consultar fontes oficiais...[/dim]"):
            try:
                response = agent.chat(user_input)
            except Exception as e:
                console.print(f"\n[red]Erro: {type(e).__name__}: {e}[/red]")
                continue

        console.print("\n[bold green]Agente[/bold green]:")
        console.print(Markdown(response.text))

        tools_used = ", ".join(tc["name"] for tc in response.tool_calls) or "(nenhuma)"
        console.print(
            f"\n[dim]Tools: {tools_used} | "
            f"Budget: {response.budget_remaining}/10[/dim]"
        )


if __name__ == "__main__":
    main()
