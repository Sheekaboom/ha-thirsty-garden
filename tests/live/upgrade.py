"""Upgrades a real Home Assistant from older versions, and checks nothing is lost.

    python tests/live/upgrade.py 655c3e7 2f64667 ...

Each argument is a git commit or tag of an older version. With --save, what that
version stored is written to tests/saved, for test_upgrade.py to load.
"""

import asyncio
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

import aiohttp
from run import ROOT, Client, check_log, fake_weather, install, prepare, ready, start, stop, use

NAME = "custom_components/thirsty_garden"


def saved(folder: Path) -> dict:
    """The integration's entry, with all plants, and its watering log."""
    entries = json.loads((folder / ".storage/core.config_entries").read_text())["data"]["entries"]
    entry = next(e for e in entries if e["domain"] == "thirsty_garden")
    log = json.loads((folder / f".storage/thirsty_garden.{entry['entry_id']}").read_text())
    return {"entry": entry, "log": log}


def confirm_port(folder: Path) -> None:
    """Home Assistant returns to its default port on restart until confirmed."""
    file = folder / ".storage/http"
    if file.exists():
        data = json.loads(file.read_text())
        if data["data"].get("pending"):
            data["data"]["stable"], data["data"]["pending"] = data["data"]["pending"], None
            file.write_text(json.dumps(data))


async def entities(client: Client) -> dict:
    registry = await client.socket("config/entity_registry/list")
    return {e["unique_id"]: e["entity_id"] for e in registry if e["platform"] == "thirsty_garden"}


async def upgrade(ref: str) -> None:
    folder = Path(tempfile.mkdtemp(prefix="thirsty-garden-"))
    prepare(folder, None)
    old = Path(tempfile.mkdtemp(prefix="thirsty-garden-old-"))
    archive = subprocess.run(["git", "archive", ref, NAME], cwd=ROOT, check=True, capture_output=True).stdout
    tarfile.open(fileobj=io.BytesIO(archive)).extractall(old, filter="data")
    version = json.loads((old / NAME / "manifest.json").read_text())["version"]
    install(old / NAME, folder / NAME)

    process = start(folder)
    try:
        async with aiohttp.ClientSession() as session:
            await ready(session, process)
            client = Client(session)
            await use(client, False, page=False)
            registry = await client.socket("config/entity_registry/list")
            device = next(e["device_id"] for e in registry if e["entity_id"] == "sensor.tomato_dryness")
            await client.call("/api/services/thirsty_garden/log_watering", {"device_id": [device], "gallons": 1})
            before = await entities(client)
            await asyncio.sleep(1)
        stop(process)
        kept = saved(folder)
        assert len(kept["entry"]["subentries"]) == 3 and kept["log"]["data"]
        if "--save" in sys.argv:
            target = ROOT / f"tests/saved/{version}.json"
            target.parent.mkdir(exist_ok=True)
            target.write_text(json.dumps(kept, indent=1, sort_keys=True) + "\n")

        confirm_port(folder)
        install(ROOT / NAME, folder / NAME)
        process = start(folder)
        async with aiohttp.ClientSession() as session:
            await ready(session, process)
            client.session = session
            await asyncio.sleep(5)
            after = await entities(client)
            assert before.items() <= after.items(), set(before.items()) - set(after.items())
            states = {s["entity_id"]: s for s in await client.call("/api/states")}
            for plant in ("tomato", "honeycrisp_apple", "lavender"):
                state = states[f"sensor.{plant}_dryness"]["state"]
                assert state not in ("unavailable", "unknown"), (plant, state)
        stop(process)
        now = saved(folder)
        assert now["log"]["data"] == kept["log"]["data"]
        for key in ("subentries", "options", "data", "entry_id"):
            assert now["entry"][key] == kept["entry"][key], key
        check_log(folder)
        print(f"upgrade from {version}: ok", flush=True)
    except BaseException:
        print("\n".join((folder / "output.txt").read_text("utf-8").splitlines()[-60:]))
        raise
    finally:
        stop(process)


async def main() -> None:
    runner = await fake_weather()
    try:
        for ref in [a for a in sys.argv[1:] if not a.startswith("--")]:
            await upgrade(ref)
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
