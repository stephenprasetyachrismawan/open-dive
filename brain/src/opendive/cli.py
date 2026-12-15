"""OpenDive command-line interface."""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

import click

from . import __version__
from .audio.stt import load_wav_pcm16, make_stt
from .brain.loop import Brain, BrainConfig, Printer
from .capture.ring import FrameRing
from .capture.windows import FakeCapturer, MssCapturer
from .clock import SessionClock
from .config import ProfileStore, load_config
from .decide import get_decider
from .providers import get_provider
from .providers.cli_subs import CLI_EXECUTABLES, resolve_cli_executable
from .rea.bridge import ReaBridge
from .safety.gate import SafetyGate
from .safety.killswitch import KillSwitch
from .server.dispatch import DryRunSink
from .server.session import BrainServer
from .telemetry import Telemetry, format_replay_table, load_run_records, run_benchmark


@click.group(help="OpenDive for Windows — voice + screen desktop agent powered by any model and morluto/rea.")
@click.version_option(__version__, prog_name="opendive")
def main() -> None:
    pass


@main.command(help="Start the local Brain WebSocket + control server for the Windows desktop app.")
@click.option("--host", default="127.0.0.1", show_default=True)
@click.option("--port", default=8765, type=int, show_default=True)
@click.option("--provider", default=None, help="Default planner spec, e.g. cli-claude, ollama:qwen2.5vl:7b")
@click.option("--decider", default=None, help="Default decider spec, e.g. local, structured:ollama:llama3.2")
def serve(host: str, port: int, provider: str | None, decider: str | None) -> None:
    cfg = load_config()
    cfg.host = host
    cfg.port = port
    cfg.control_port = port + 2
    if provider:
        cfg.default_planner = provider
    if decider:
        cfg.default_decider = decider

    async def _serve() -> None:
        server = BrainServer(cfg)
        await server.start()
        click.echo(f"OpenDive Brain listening on ws://{cfg.host}:{server.ws_port}/v1/session (ctrl:{server.control_port})")
        try:
            await asyncio.Future()
        except (KeyboardInterrupt, asyncio.CancelledError):
            pass
        finally:
            await server.close()

    try:
        asyncio.run(_serve())
    except KeyboardInterrupt:
        pass


@main.command(help="Run a single OpenDive task from the CLI (dry-run by default).")
@click.option("--text", default=None, help="Natural language task text.")
@click.option("--voice-file", default=None, type=click.Path(exists=True, dir_okay=False), help="WAV file to transcribe and run.")
@click.option("--provider", default=None, help="Planner spec (default from config or fake:demo).")
@click.option("--decider", default="local", show_default=True)
@click.option("--dry-run/--live", default=True, show_default=True)
@click.option("--real-capture", is_flag=True, help="Capture local display with mss instead of synthetic test frame.")
def run(
    text: str | None,
    voice_file: str | None,
    provider: str | None,
    decider: str,
    dry_run: bool,
    real_capture: bool,
) -> None:
    cfg = load_config()

    async def _run() -> int:
        prompt = text
        if not prompt and voice_file:
            pcm, rate = load_wav_pcm16(voice_file)
            stt = make_stt(cfg.stt_backend)
            prompt = await stt.transcribe(pcm, sample_rate=rate)
            click.echo(f"Transcribed: {prompt}")
        if not prompt:
            raise click.UsageError("Supply --text or --voice-file")

        clock = SessionClock()
        ring = FrameRing()
        cap = MssCapturer() if real_capture else FakeCapturer()
        await ring.push(cap.capture(ts=clock.now()))

        prov = get_provider(provider or cfg.default_planner, config=cfg)
        dec = get_decider(decider, config=cfg)
        gate = SafetyGate(decider=dec, live=not dry_run, review_every_step=cfg.safety.review_every_step)
        sink = DryRunSink()
        telemetry = Telemetry(cfg.runs_dir, clock, session_id="cli_" + str(int(clock.now() * 1000))) if cfg.log_sessions else None
        brain = Brain(
            provider=prov,
            decider=dec,
            ring=ring,
            executor=sink,
            gate=gate,
            clock=clock,
            telemetry=telemetry,
            killswitch=KillSwitch(),
            config=BrainConfig(dry_run=dry_run, coordinate_space=cfg.coordinate_space),
            printer=Printer(clock),
        )
        result = await brain.run(prompt)
        click.echo(f"Status: {result.status} | Turns: {result.turns} | Commands: {result.commands} | Summary: {result.summary}")
        for cmd in sink.recorded:
            click.echo(f"  > {cmd.raw}")
        return 0 if result.status in {"done", "stopped"} else 1

    raise SystemExit(asyncio.run(_run()))


@main.command(help="Check local environment: CLI AI subscriptions, API key env vars, and morluto/rea availability.")
@click.option("--json-out", "as_json", is_flag=True, help="Output machine-readable JSON.")
def doctor(as_json: bool) -> None:
    cfg = load_config()

    async def _check() -> dict[str, object]:
        rea = ReaBridge(cfg.rea)
        rea_info = await rea.check_availability()
        cli_status = {
            vendor: (resolve_cli_executable(vendor) or "missing")
            for vendor in CLI_EXECUTABLES
        }
        env_keys = {
            name: bool(os.environ.get(name, "").strip())
            for name in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY")
        }
        return {
            "version": __version__,
            "platform": sys.platform,
            "python": sys.version.split()[0],
            "cli_subscriptions": cli_status,
            "api_keys_present": env_keys,
            "rea": rea_info.to_dict(),
        }

    report = asyncio.run(_check())
    if as_json:
        click.echo(json.dumps(report, indent=2))
        return

    click.echo(f"OpenDive v{report['version']} ({report['platform']}, Python {report['python']})")
    click.echo("\nCLI AI Subscriptions:")
    for vendor, path in report["cli_subscriptions"].items():  # type: ignore[union-attr]
        click.echo(f"  - {vendor:<14}: {path}")
    click.echo("\nAPI Keys in Environment (presence only):")
    for k, present in report["api_keys_present"].items():  # type: ignore[union-attr]
        click.echo(f"  - {k:<20}: {'set' if present else 'unset'}")
    rea_d = report["rea"]  # type: ignore[assignment]
    click.echo("\nmorluto/rea (rea-agents):")
    click.echo(f"  - available         : {rea_d['available']}")
    click.echo(f"  - windows_native_ui : {rea_d['windows_native_ui']}")
    if rea_d.get("reason"):
        click.echo(f"  - note              : {rea_d['reason']}")


@main.command("inspect-app", help="Inspect a desktop application folder or binary using morluto/rea.")
@click.argument("target_path", type=click.Path(exists=False))
@click.option("--kind", type=click.Choice(["desktop", "js", "managed"]), default="desktop", show_default=True)
def inspect_app(target_path: str, kind: str) -> None:
    cfg = load_config()
    rea = ReaBridge(cfg.rea)

    async def _go() -> dict[str, object]:
        if kind == "js":
            res = await rea.analyze_javascript_application(target_path)
        elif kind == "managed":
            res = await rea.inspect_managed_artifact(target_path)
        else:
            res = await rea.inspect_desktop_application(target_path)
        return res.to_dict()

    click.echo(json.dumps(asyncio.run(_go()), indent=2))


@main.command(help="Start the OpenDive MCP server (stdio by default, or --http host:port).")
@click.option("--http", "http_bind", default=None, help="Serve streamable HTTP on host:port (requires OPENDIVE_MCP_TOKEN).")
def mcp(http_bind: str | None) -> None:
    from .mcp import build

    if http_bind:
        host, _, port_s = http_bind.partition(":")
        server = build(http=True)
        server.run(
            transport="streamable-http",
            host=host or "127.0.0.1",
            port=int(port_s or "8766"),
            stateless_http=True,
        )
    else:
        server = build(http=False)
        server.run(transport="stdio")


@main.group(help="Inspect and test configured Personal AI profiles.")
def profiles() -> None:
    pass


@profiles.command("list")
def profiles_list() -> None:
    store = ProfileStore()
    for p in store.load():
        click.echo(f"{p.id:<14} {p.to_spec():<28} {p.name}")


@profiles.command("test")
@click.argument("spec")
def profiles_test(spec: str) -> None:
    cfg = load_config()
    prov = get_provider(spec, config=cfg)
    ok, msg = asyncio.run(prov.test_connection())
    click.echo(f"{'OK' if ok else 'FAILED'}: {msg}")
    if not ok:
        raise SystemExit(1)


@main.command(help="Print Six Clocks timing breakdown from a saved runs/ directory or JSONL file.")
@click.argument("path", default="runs", type=click.Path())
def replay(path: str) -> None:
    records = load_run_records(Path(path))
    click.echo(format_replay_table(records))


@main.command(help="Run quick local JPEG encode/decode micro-benchmark.")
def bench() -> None:
    click.echo(json.dumps(run_benchmark(), indent=2))
