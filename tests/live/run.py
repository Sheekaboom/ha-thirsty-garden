"""Starts a real Home Assistant with this integration and uses it.

Covers releases the pytest plugin does not support yet. Needs `homeassistant`
installed; run `python tests/live/install.py` first.

    python tests/live/run.py [folder of the backyard_weather integration]

With --keep, Home Assistant stays up for a look in the browser.
"""

import asyncio
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

import aiohttp
from aiohttp import web

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tests.fake_weather import make_payload  # noqa: E402

HA, FAKE = 8124, 9912
BASE = f"http://localhost:{HA}"
CONFIG = f"""
homeassistant:
  name: Test
  latitude: 40
  longitude: -100
  elevation: 1000
  unit_system: us_customary
  time_zone: America/Chicago
  country: US
http:
  server_port: {HA}
frontend:
config:
recorder:
template:
  - sensor:
      - {{name: Station temperature, unique_id: a, state: "82", unit_of_measurement: "°F", device_class: temperature, state_class: measurement}}
      - {{name: Station humidity, unique_id: b, state: "35", unit_of_measurement: "%", device_class: humidity, state_class: measurement}}
      - {{name: Station rain, unique_id: c, state: "0.1", unit_of_measurement: in, device_class: precipitation, state_class: total_increasing}}
"""


async def fake_weather() -> web.AppRunner:
    async def meteo(_request):
        return web.json_response(make_payload(lat=40, lon=-100, temp=float(os.environ.get("FAKE_TEMP", 26))))

    async def names(_request):
        return web.json_response({"results": []})

    app = web.Application()
    app.router.add_get("/meteo", meteo)
    app.router.add_get("/inat/taxa/autocomplete", names)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "localhost", FAKE).start()
    return runner


def install(source: Path, target: Path) -> None:
    """Copy the integration, pointed at the fake services."""
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(source, target, ignore=shutil.ignore_patterns("__pycache__"))
    const = target / "const.py"
    text = const.read_text("utf-8")
    text = text.replace("https://api.open-meteo.com/v1/forecast", f"http://localhost:{FAKE}/meteo")
    const.write_text(text.replace("https://api.inaturalist.org/v1", f"http://localhost:{FAKE}/inat"), "utf-8")


def prepare(folder: Path, backyard: str | None) -> None:
    (folder / "configuration.yaml").write_text(CONFIG, "utf-8")
    target = folder / "custom_components"
    target.mkdir()
    install(ROOT / "custom_components/thirsty_garden", target / "thirsty_garden")
    if backyard:
        shutil.copytree(backyard, target / "backyard_weather", ignore=shutil.ignore_patterns("__pycache__"))


class Client:
    def __init__(self, session: aiohttp.ClientSession) -> None:
        self.session, self.token = session, None

    async def call(self, path, data=None, form=False, method=None):
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        body = {"data" if form else "json": data} if data is not None else {}
        method = method or ("POST" if data is not None else "GET")
        async with self.session.request(method, BASE + path, headers=headers, **body) as response:
            text = await response.text()
            assert response.status < 400, (path, response.status, text[:500])
            return json.loads(text) if text else None

    async def flow(self, path, handler, *steps):
        result = await self.call(path, {"handler": handler})
        for step in steps:
            if callable(step):
                step = step(result)
            result = await self.call(f"{path}/{result['flow_id']}", step)
            assert not result.get("errors"), result["errors"]
        return result

    async def socket(self, kind, **data):
        async with self.session.ws_connect(BASE + "/api/websocket") as ws:
            await ws.receive_json()
            await ws.send_json({"type": "auth", "access_token": self.token})
            await ws.receive_json()
            await ws.send_json({"id": 1, "type": kind, **data})
            return (await ws.receive_json())["result"]


def defaults(result, **changes):
    return {**{f["name"]: f["default"] for f in result["data_schema"] if "default" in f}, **changes}


async def use(client: Client, backyard: bool, page: bool = True) -> dict:
    cid = BASE + "/"
    user = await client.call("/api/onboarding/users", {
        "client_id": cid, "name": "Test", "username": "test", "password": "only-for-this-test", "language": "en"})
    tokens = await client.call("/auth/token", {
        "grant_type": "authorization_code", "code": user["auth_code"], "client_id": cid}, form=True)
    client.token = tokens["access_token"]
    for step in ("core_config", "analytics"):
        await client.call(f"/api/onboarding/{step}", {})
    await client.call("/api/onboarding/integration", {"client_id": cid, "redirect_uri": cid})

    flows = "/api/config/config_entries/flow"
    if backyard:
        made = await client.flow(flows, "backyard_weather", lambda r: defaults(r, companions=False, overview=False))
        await client.flow("/api/config/config_entries/options/flow", made["result"]["entry_id"],
            {"next_step_id": "sensors"},
            {"temperature": "sensor.station_temperature", "humidity": "sensor.station_humidity", "rain_today": "sensor.station_rain"})
        await asyncio.sleep(3)

    made = await client.flow(flows, "thirsty_garden", defaults)
    entry = made["result"]["entry_id"]
    for query, extra in (("tomato", {"days_since_water": 12, "emitters": 2}), ("honeycrisp", {"spread": 96}), ("lavender", {})):
        await client.flow("/api/config/config_entries/subentries/flow", [entry, "plant"],
            {"query": query}, lambda r: {"match": r["data_schema"][0]["default"]},
            lambda r, extra=extra: defaults(r, **extra))
    await asyncio.sleep(2)

    if not page:  # older versions had no page
        return tokens
    panels = await client.socket("get_panels")
    assert panels["gardening"]["title"] == "Gardening", panels.get("gardening")
    for part in ("card", "panel"):
        async with client.session.get(f"{BASE}/thirsty_garden/thirsty-garden-{part}.js") as response:
            assert response.status == 200

    states = {s["entity_id"]: s for s in await client.call("/api/states")}
    dry = [s for e, s in states.items() if e.endswith("_dryness")]
    assert len(dry) == 3 and all(float(s["state"]) >= 0 for s in dry), dry
    source = states["sensor.garden_weather_source"]
    print("weather source:", source["state"], source["attributes"])
    assert ("wx_temperature" in source["attributes"]["temperature"]) is backyard
    assert ("wx_rain_today" in source["attributes"]["rain"]) is backyard

    registry = await client.socket("config/entity_registry/list")
    device = next(e["device_id"] for e in registry if e["entity_id"] == "sensor.tomato_dryness")
    before = float(states["sensor.tomato_dryness"]["state"])
    await client.call("/api/services/thirsty_garden/log_watering", {"device_id": [device], "gallons": 1})
    after = float((await client.call("/api/states/sensor.tomato_dryness"))["state"])
    assert after < before or "FAKE_TEMP" in os.environ, (before, after)
    await client.call("/api/services/thirsty_garden/undo_watering", {"device_id": [device]})
    return {**tokens, "hassUrl": BASE, "clientId": cid, "expires": 9999999999999}


def start(folder: Path) -> subprocess.Popen:
    # Run from its own folder: Python would otherwise load the repository's copy.
    with (folder / "output.txt").open("a") as output:
        return subprocess.Popen(
            [sys.executable, "-W", "ignore", "-m", "homeassistant", "-c", str(folder), "--skip-pip"],
            cwd=folder, stdout=output, stderr=subprocess.STDOUT)


async def ready(session: aiohttp.ClientSession, process: subprocess.Popen) -> None:
    deadline = time.time() + 120
    while True:
        assert process.poll() is None and time.time() < deadline, "Home Assistant did not start"
        try:
            async with session.get(BASE + "/manifest.json") as response:
                if response.status == 200:
                    return
        except aiohttp.ClientError:
            pass
        await asyncio.sleep(1)


def stop(process: subprocess.Popen) -> None:
    if process.poll() is None:
        process.terminate()
        process.wait(60)


def check_log(folder: Path) -> None:
    lines = (folder / "output.txt").read_text("utf-8").splitlines()
    bad = [x for x in lines if "thirsty_garden" in x and any(w in x for w in ("ERROR", "Traceback", "deprecated"))]
    assert not bad, bad


async def main() -> None:
    args = [a for a in sys.argv[1:] if a != "--keep"]
    folder = Path(tempfile.mkdtemp(prefix="thirsty-garden-"))
    prepare(folder, args[0] if args else None)
    runner = await fake_weather()
    process = start(folder)
    try:
        async with aiohttp.ClientSession() as session:
            await ready(session, process)
            tokens = await use(Client(session), bool(args))
            if "--keep" in sys.argv:
                (folder / "tokens.json").write_text(json.dumps(tokens))
                print("running in", folder, flush=True)
                while process.poll() is None:
                    await asyncio.sleep(1)
        check_log(folder)
        print("ok")
    except BaseException:
        print("\n".join((folder / "output.txt").read_text("utf-8").splitlines()[-60:]))
        raise
    finally:
        stop(process)
        await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
