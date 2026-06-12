"""HTTP client + local CLI config (~/.config/serverchi/config.json)."""

import json
import sys
from pathlib import Path

import httpx
from rich.console import Console

console = Console()
err_console = Console(stderr=True)

CONFIG_PATH = Path.home() / ".config" / "serverchi" / "config.json"
DEFAULT_SERVER = "http://127.0.0.1:8585"


def load_cli_config() -> dict:
    if CONFIG_PATH.is_file():
        return json.loads(CONFIG_PATH.read_text())
    return {}


def save_cli_config(config: dict) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(config, indent=2))
    CONFIG_PATH.chmod(0o600)  # may hold the API token


def api() -> httpx.Client:
    config = load_cli_config()
    headers = {}
    if config.get("token"):
        headers["Authorization"] = f"Bearer {config['token']}"
    return httpx.Client(
        base_url=config.get("server", DEFAULT_SERVER) + "/api",
        headers=headers,
        timeout=30,
    )


def die(message: str) -> None:
    err_console.print(f"[red]✗[/red] {message}")
    sys.exit(1)


def handle(response: httpx.Response) -> dict | list | None:
    if response.status_code == 401:
        die("Not authorized. Run: serverchi login")
    if response.status_code >= 400:
        try:
            die(response.json().get("detail", response.text))
        except json.JSONDecodeError:
            die(f"Server error ({response.status_code}): {response.text[:200]}")
    if response.status_code == 204:
        return None
    return response.json()
