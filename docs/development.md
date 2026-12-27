# Development

```bash
python3.14 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
.venv/bin/pytest
node --test tests/js/*.test.mjs
```

```mermaid
flowchart LR
    CF["config_flow.py<br/>screens"] --> PL["plants.py<br/>lookup"]
    PL --> DB[("data/plants.json")]
    CF --> CO["coordinator.py<br/>updates and log"]
    WE["weather.py<br/>online and local"] --> CO
    MO["model.py<br/>water balance"] --> CO
    CO --> EN["sensor.py<br/>binary_sensor.py<br/>button.py"]
    EN --> CA["www/<br/>thirsty-garden-card.js"]
    CA -->|log_watering| IN["__init__.py<br/>actions"]
    IN --> CO
```

`model.py` does not import Home Assistant, so it can be run and tested alone.

## What CI checks

Every push to `main`, every pull request, and once a week:

| Job | Checks |
|---|---|
| Integration tests | The water model against a published FAO-56 example, setup and editing, sensors, logging, privacy and bad input |
| Dashboard card tests | Sorting, units, amount entry, and that outside text cannot become page code |
| Home Assistant validation | `hassfest`, Home Assistant's own checker |
| HACS validation | That HACS can install the repository |

Dependabot suggests updates monthly. `habluetooth` is pinned in `requirements_test.txt` only because the test package needs the exact version that matches its Home Assistant release, so update the two together.

## Releasing

Change the version in both `manifest.json` and `const.py`. The second one makes browsers load the new card.
