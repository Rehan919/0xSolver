"""
app.py — 0xSolver root entry point.
Delegates to ui/app.py for web server.
Usage:
  python app.py serve              # start web UI
  python app.py solve "challenge"  # CLI solve
  python app.py check              # check system
"""

import os
import sys
import yaml
import click
from pathlib import Path
from rich.console import Console

console = Console()
ROOT = Path(__file__).resolve().parent


def _load_config():
    with open(ROOT / "config.yaml", "r") as f:
        return yaml.safe_load(f)


@click.group()
def cli():
    """0xSolver — Autonomous CTF flag extractor."""
    pass


@cli.command()
@click.option("--host", default="0.0.0.0", help="Server host")
@click.option("--port", default=5000, type=int, help="Server port")
@click.option("--debug", is_flag=True, help="Enable debug mode")
def serve(host, port, debug):
    """Start the web UI server."""
    # Add project root to path
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))

    from ui.app import create_app
    app, socketio = create_app(str(ROOT / "config.yaml"))

    console.print(f"[cyan]+==================================+[/cyan]")
    console.print(f"[cyan]|    0xSolver Web UI               |[/cyan]")
    console.print(f"[cyan]+==================================+[/cyan]")
    console.print(f"[green]>> http://{host if host != '0.0.0.0' else 'localhost'}:{port}[/green]\n")
    socketio.run(app, host=host, port=port, debug=debug, allow_unsafe_werkzeug=True)


@cli.command()
@click.argument("challenge", required=False)
@click.option("--file", "-f", type=click.Path(exists=True), help="Challenge file path")
@click.option("--url", "-u", help="Challenge URL")
@click.option("--category", "-c",
              type=click.Choice(["pwn", "rev", "web", "crypto", "forensics", "misc"]),
              help="Force category")
@click.option("--text", "-t", help="Challenge description text")
@click.option("--verbose/--quiet", "-v/-q", default=True)
def solve(challenge, file, url, category, text, verbose):
    """Solve a CTF challenge from the command line."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))

    from agent.agent import CTFAgent

    challenge_text = challenge or text or ""
    if not challenge_text and not file and not url:
        console.print("[red]Error: Provide challenge text, --file, or --url[/red]")
        return

    console.print("[cyan]+==================================+[/cyan]")
    console.print("[cyan]|        0xSolver v1.0             |[/cyan]")
    console.print("[cyan]+==================================+[/cyan]\n")

    cfg = _load_config()
    agent = CTFAgent(config_path=str(ROOT / "config.yaml"), verbose=verbose)
    result = agent.solve(challenge=challenge_text, file_path=file, url=url, category=category)

    console.print("\n" + "-" * 50)
    if result["flag"]:
        console.print(f"[bold green]FLAG: {result['flag']}[/bold green]")
    else:
        console.print(f"[bold red]No flag found ({result['iterations']} iterations)[/bold red]")
        if result.get("error"):
            console.print(f"[red]  Error: {result['error']}[/red]")
    console.print(f"[dim]Category: {result.get('category', '?')} | Iterations: {result['iterations']}[/dim]")


@cli.command()
def check():
    """Check system requirements (Ollama, models, tools)."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))

    from agent.llm import OllamaLLM
    cfg = _load_config()

    console.print("[cyan]Checking 0xSolver system...[/cyan]\n")

    # Python version
    import platform
    console.print(f"  Python : {platform.python_version()}")

    # Ollama
    llm = OllamaLLM(
        primary_model=cfg["model"]["primary"],
        fallback_model=cfg["model"]["fallback"],
        ollama_url=cfg["model"]["ollama_url"],
        gpu_config=cfg.get("gpu", {}),
    )
    if llm.check_ollama():
        models = llm.list_models()
        console.print(f"  [green]Ollama : running[/green]")
        console.print(f"  Models : {', '.join(models) if models else '(none pulled)'}")
        sel = llm.select_model()
        console.print(f"  Active : [cyan]{sel}[/cyan]")
    else:
        console.print(f"  [red]Ollama : NOT running[/red]")
        console.print(f"  [yellow]-> Start Ollama: ollama serve[/yellow]")
        console.print(f"  [yellow]-> Pull model:   ollama pull {cfg['model']['primary']}[/yellow]")

    # GPU / Hardware
    console.print()
    gpu = llm.gpu_summary()
    if gpu.get("detected"):
        console.print(f"  [green]GPU    : detected[/green] (mode: {gpu['mode']})")
        if "nvidia" in gpu:
            n = gpu["nvidia"]
            console.print(
                f"  Device : [cyan]{n['name']}[/cyan]  "
                f"VRAM {n['vram_used_mb']}/{n['vram_total_mb']} MB  "
                f"driver {n['driver']}"
            )
        console.print(f"  Layers : num_gpu={gpu['num_gpu_layers']}  main_gpu={gpu['main_gpu']}  threads={gpu['num_thread']}")
        if "loaded_model" in gpu:
            lm = gpu["loaded_model"]
            console.print(f"  Loaded : {lm['name']}  →  {lm['processor']}")
    else:
        console.print(f"  [yellow]GPU    : not detected[/yellow] (mode: {gpu['mode']}, running on CPU)")
        console.print(f"  [dim]-> Install NVIDIA drivers + CUDA-enabled Ollama for GPU acceleration[/dim]")

    # Optional tools
    console.print()
    checks = {
        "pwntools": "from pwn import *",
        "angr":     "import angr",
        "z3":       "import z3",
        "playwright":"from playwright.sync_api import sync_playwright",
        "binwalk":  "import binwalk",
        "scapy":    "from scapy.all import rdpcap",
    }
    for name, stmt in checks.items():
        try:
            exec(stmt)
            console.print(f"  [green][OK][/green] {name}")
        except Exception:
            console.print(f"  [yellow][--][/yellow] {name} (optional)")


if __name__ == "__main__":
    cli()