"""serverchi CLI — full name, no shortcuts. It's the brand."""

import time
import webbrowser

import httpx
import typer
from rich.table import Table

from serverchi.cli.client import (
    DEFAULT_SERVER,
    api,
    console,
    die,
    handle,
    load_cli_config,
    save_cli_config,
)

app = typer.Typer(
    name="serverchi",
    help="serverchi — the one who handles your servers.",
    no_args_is_help=True,
)
config_app = typer.Typer(help="Manage app environment variables.", no_args_is_help=True)
app.add_typer(config_app, name="config")

STATUS_STYLE = {
    "running": "green",
    "building": "yellow",
    "stopped": "dim",
    "crashed": "red",
    "new": "cyan",
}


def _styled_status(status: str) -> str:
    return f"[{STATUS_STYLE.get(status, 'white')}]{status}[/]"


# ── Auth ─────────────────────────────────────────────────────────────────────

@app.command()
def login(
    server: str = typer.Option(DEFAULT_SERVER, help="serverchi server URL"),
    token: str = typer.Option("", help="API token (skip if the server has none)"),
):
    """Connect this machine to a serverchi server."""
    config = load_cli_config()
    config["server"] = server.rstrip("/")
    if token:
        config["token"] = token
    save_cli_config(config)
    try:
        response = httpx.get(config["server"] + "/healthz", timeout=10)
        response.raise_for_status()
        console.print(f"[green]✓[/green] Connected to {config['server']} "
                      f"(serverchi {response.json().get('version', '?')})")
    except httpx.HTTPError:
        console.print(f"[yellow]⚠[/yellow] Saved, but {config['server']} is not reachable right now.")


@app.command()
def logout():
    """Forget the saved server and token."""
    save_cli_config({})
    console.print("[green]✓[/green] Logged out.")


# ── Deploy ───────────────────────────────────────────────────────────────────

@app.command()
def deploy(
    repo_url: str = typer.Argument(..., help="GitHub repository URL"),
    name: str = typer.Option(None, "--name", help="App name (default: repo name)"),
    dir: str = typer.Option(None, "--dir", help="Project subdirectory inside the repo"),
    env: list[str] = typer.Option([], "--env", "-e", help="KEY=VALUE (repeatable)"),
    managed_db: bool = typer.Option(False, "--managed-db", help="Provision a serverchi database"),
):
    """Deploy a GitHub repository. The main event."""
    env_vars = {}
    for pair in env:
        if "=" not in pair:
            die(f"--env expects KEY=VALUE, got '{pair}'")
        key, value = pair.split("=", 1)
        env_vars[key] = value

    with api() as client:
        data = handle(client.post("/apps", json={
            "repo_url": repo_url,
            "name": name,
            "subdir": dir,
            "env_vars": env_vars,
            "use_managed_db": managed_db,
        }))
        _follow_deployment(client, data["name"])


def _follow_deployment(client: httpx.Client, app_name: str) -> None:
    """Poll the latest deployment and print new log lines as they appear."""
    printed = 0
    while True:
        data = handle(client.get(f"/apps/{app_name}/deployments/latest"))
        log = data.get("log", "")
        if len(log) > printed:
            console.print(log[printed:], end="")
            printed = len(log)
        if data["status"] in ("succeeded", "failed"):
            raise typer.Exit(0 if data["status"] == "succeeded" else 1)
        time.sleep(1)


# ── App lifecycle ────────────────────────────────────────────────────────────

@app.command()
def apps():
    """List all deployed apps."""
    with api() as client:
        items = handle(client.get("/apps"))
    if not items:
        console.print("No apps yet. Deploy one:  serverchi deploy <github-url>")
        return
    table = Table(box=None, header_style="bold")
    table.add_column("NAME")
    table.add_column("STATUS")
    table.add_column("URL")
    table.add_column("REPO")
    for item in items:
        table.add_row(item["name"], _styled_status(item["status"]), item["url"], item["repo_url"])
    console.print(table)


@app.command()
def status(app_name: str):
    """Show whether an app is running, building, or crashed."""
    with api() as client:
        data = handle(client.get(f"/apps/{app_name}/status"))
    console.print(f"{data['name']}  {_styled_status(data['status'])}  {data['url']}")
    latest = data.get("latest_deployment")
    if latest:
        console.print(f"Last deploy: {latest['status']} at {latest['created_at']}")
        if latest.get("error"):
            console.print(f"[red]{latest['error']}[/red]")


@app.command()
def logs(
    app_name: str,
    tail: int = typer.Option(200, help="Number of lines"),
    follow: bool = typer.Option(False, "--follow", "-f", help="Keep polling for new logs"),
):
    """Tail container logs."""
    with api() as client:
        previous = ""
        while True:
            data = handle(client.get(f"/apps/{app_name}/logs", params={"tail": tail}))
            current = data["logs"]
            if current != previous:
                new = current[len(previous):] if current.startswith(previous) else current
                console.print(new, end="")
                previous = current
            if not follow:
                break
            time.sleep(2)


@app.command(name="open")
def open_app(app_name: str):
    """Open the app's subdomain in a browser."""
    with api() as client:
        data = handle(client.get(f"/apps/{app_name}"))
    console.print(f"Opening {data['url']} ...")
    webbrowser.open(data["url"])


@app.command()
def restart(app_name: str):
    """Restart the app container."""
    with api() as client:
        data = handle(client.post(f"/apps/{app_name}/restart"))
    console.print(f"[green]✓[/green] {data['name']} restarted — {data['url']}")


@app.command()
def stop(app_name: str):
    """Stop the app container (keeps config and image)."""
    with api() as client:
        data = handle(client.post(f"/apps/{app_name}/stop"))
    console.print(f"[green]✓[/green] {data['name']} stopped.")


@app.command()
def destroy(
    app_name: str,
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
):
    """Tear down container, subdomain, and managed database."""
    if not yes:
        typer.confirm(f"Destroy '{app_name}' and everything attached to it?", abort=True)
    with api() as client:
        handle(client.delete(f"/apps/{app_name}"))
    console.print(f"[green]✓[/green] {app_name} destroyed.")


@app.command()
def redeploy(app_name: str):
    """Pull the latest code from the same GitHub URL and rebuild."""
    with api() as client:
        handle(client.post(f"/apps/{app_name}/redeploy"))
        _follow_deployment(client, app_name)


# ── Config ───────────────────────────────────────────────────────────────────

@config_app.command("set")
def config_set(app_name: str, pairs: list[str] = typer.Argument(..., help="KEY=VALUE ...")):
    """Set environment variables (takes effect on next deploy/restart)."""
    env_vars = {}
    for pair in pairs:
        if "=" not in pair:
            die(f"Expected KEY=VALUE, got '{pair}'")
        key, value = pair.split("=", 1)
        env_vars[key] = value
    with api() as client:
        handle(client.put(f"/apps/{app_name}/config", json={"env_vars": env_vars}))
    console.print(
        f"[green]✓[/green] Set {', '.join(env_vars)}. "
        f"Run [bold]serverchi redeploy {app_name}[/bold] to apply."
    )


@config_app.command("list")
def config_list(app_name: str):
    """List environment variables (values are masked)."""
    with api() as client:
        data = handle(client.get(f"/apps/{app_name}/config"))
    if not data:
        console.print("No variables set.")
        return
    for key, value in sorted(data.items()):
        console.print(f"{key}={value}")


@config_app.command("unset")
def config_unset(app_name: str, key: str):
    """Remove an environment variable."""
    with api() as client:
        handle(client.delete(f"/apps/{app_name}/config/{key}"))
    console.print(
        f"[green]✓[/green] Unset {key}. "
        f"Run [bold]serverchi redeploy {app_name}[/bold] to apply."
    )


if __name__ == "__main__":
    app()
