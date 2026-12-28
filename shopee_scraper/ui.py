"""Terminal UI: welcome screen, prompts, progress and result panels."""

from __future__ import annotations

import sys
from typing import Optional

from prompt_toolkit import PromptSession
from rich.console import Console
from rich.panel import Panel
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    TextColumn,
    TimeElapsedColumn,
    TimeRemainingColumn,
)
from rich.table import Table
from rich.text import Text

console = Console()
_prompt_session: Optional[PromptSession] = None


def _prompt() -> PromptSession:
    global _prompt_session
    if _prompt_session is None:
        _prompt_session = PromptSession()
    return _prompt_session


def _ask(text: str) -> str:
    if sys.stdin.isatty():
        return _prompt().prompt(text)
    return input(text)


def welcome(version: str, speed: str, out_dir: str, session_path: str) -> None:
    table = Table(title="Shopee Product Scraper", show_header=False, box=None)
    table.add_column(style="cyan", justify="left")
    table.add_column(style="white")
    table.add_row("Program", f"Shopee Product Scraper {version}")
    table.add_row("Sesi", session_path)
    table.add_row("Kecepatan", speed)
    table.add_row("Output", out_dir)
    console.print(
        Panel.fit(
            table,
            title="[bold green]Shopee[/bold green]",
            border_style="green",
        )
    )
    console.print()


def ask_link() -> str:
    return _ask("Link toko Shopee: ")


def ask_speed(default: str = "normal") -> str:
    choices = {"low", "normal", "fast", "max"}
    while True:
        raw = _ask(f"Kecepatan [low/normal/fast/max] ({default}): ").strip().lower()
        value = raw or default
        if value in choices:
            return value
        console.print("[red]Pilihan tidak valid. Gunakan low, normal, fast, atau max.[/red]")


def prompt_curl() -> str:
    console.print(
        Panel(
            Text.from_markup(
                "[bold]Tempel cURL dari browser.[/bold]\n"
                "Setelah selesai, tekan [cyan]Enter dua kali[/cyan] untuk submit.\n"
                "cURL tidak akan ditampilkan ulang."
            ),
            title="Input cURL",
            border_style="cyan",
        )
    )
    lines: list[str] = []
    pending_empty = False
    while True:
        try:
            line = input()
        except EOFError:
            break
        if line == "":
            if pending_empty:
                return "\n".join(lines)
            pending_empty = True
            continue
        pending_empty = False
        lines.append(line)
    return "\n".join(lines)


def session_valid(slug: str, shop_name: str, speed: str, out_dir: str) -> None:
    console.clear()
    text = Text()
    text.append("Toko: ", style="cyan")
    text.append(f"{shop_name} ({slug})\n")
    text.append("Kecepatan: ", style="cyan")
    text.append(f"{speed}\n")
    text.append("Output: ", style="cyan")
    text.append(out_dir)
    console.print(
        Panel(
            text,
            title="[bold green]Session valid[/bold green]",
            border_style="green",
        )
    )
    console.print()


def progress() -> Progress:
    return Progress(
        TextColumn("[bold blue]{task.description}"),
        BarColumn(bar_width=None),
        MofNCompleteColumn(),
        TimeElapsedColumn(),
        TimeRemainingColumn(),
        transient=True,
    )


def success(path: str, count: int) -> None:
    console.print(
        Panel.fit(
            Text.from_markup(
                f"[bold green]Scraping berhasil[/bold green]\n"
                f"File: {path}\nJumlah produk: {count}"
            ),
            border_style="green",
        )
    )


def error(message: str) -> None:
    console.print(f"[red]{message}[/red]")


def info(message: str) -> None:
    console.print(message)