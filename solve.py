#!/usr/bin/env python3
"""
solve.py — Standalone CLI entrypoint for 0xSolver.
Usage:
    python solve.py "challenge description"
    python solve.py --file challenge.bin
    python solve.py --url http://chall.ctf.io:9001 --category web
    python solve.py --file enc.txt --category crypto
"""

import sys
import click
from rich.console import Console
from agent.agent import CTFAgent
from agent.parser import FlagExtractor

console = Console()


@click.command()
@click.argument("challenge", required=False)
@click.option("--file", "-f", type=click.Path(exists=True), help="Challenge file path")
@click.option("--url", "-u", help="Challenge URL")
@click.option("--category", "-c", type=click.Choice(["pwn", "rev", "web", "crypto", "forensics", "misc"]))
@click.option("--text", "-t", help="Challenge description text")
@click.option("--verbose/--quiet", "-v/-q", default=True)
def main(challenge, file, url, category, text, verbose):
    """0xSolver — Solve a CTF challenge autonomously."""
    challenge_text = challenge or text or ""

    if not challenge_text and not file and not url:
        console.print("[red]Error: Provide challenge text, --file, or --url[/red]")
        console.print("Usage: python solve.py \"description\" | --file path | --url http://...")
        sys.exit(1)

    console.print("[cyan]+==================================+[/cyan]")
    console.print("[cyan]|        0xSolver v1.0             |[/cyan]")
    console.print("[cyan]+==================================+[/cyan]\n")

    agent = CTFAgent(config_path="config.yaml", verbose=verbose)
    result = agent.solve(
        challenge=challenge_text,
        file_path=file,
        url=url,
        category=category,
    )

    console.print("\n" + "=" * 50)
    if result["flag"]:
        console.print(f"[bold green]> FLAG: {result['flag']}[/bold green]")
    else:
        console.print(f"[bold red]> No flag found ({result['iterations']} iterations)[/bold red]")
        if result.get("error"):
            console.print(f"[red]  Error: {result['error']}[/red]")

    console.print(f"[dim]Category: {result.get('category', '?')} | Iterations: {result['iterations']}[/dim]")


if __name__ == "__main__":
    main()
