# Development

```bash
python3.14 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
.venv/bin/pytest
node --test tests/js/*.test.mjs
```

To try it in the newest Home Assistant, in a separate virtual environment:

```bash
python tests/live/install.py
python tests/live/run.py --keep
```

```mermaid
flowchart LR
    CF["config_flow.py<br/>screens"] --> PL["plants.py<br/>lookup"]
    PL --> DB[("data/plants.json")]
    CF --> CO["coordinator.py<br/>updates and log"]
    SE["season.py<br/>daylight"] --> WE
    WE["weather.py<br/>online and local"] --> CO
    MO["model.py<br/>water balance"] --> CO
    CO --> EN["sensor.py<br/>binary_sensor.py<br/>button.py"]
    EN --> CA["www/<br/>thirsty-garden-card.js"]
    CA -->|log_watering| IN["__init__.py<br/>actions"]
    IN --> CO
    IN --> PA["www/<br/>thirsty-garden-panel.js<br/>Gardening page"]
    PA --> CA
```

`model.py` does not import Home Assistant, so it can be run and tested alone.

## What CI checks

Every push to `main`, every pull request, and once a week:

| Job | Checks |
|---|---|
| Integration tests | The water model against a published FAO-56 example, setup and editing, sensors, logging, privacy and bad input |
| Newest Home Assistant | Starts the latest release, adds plants and logs water, alone and with Backyard Weather. Then installs each older version, adds plants, updates to this one, and checks that every plant, setting, log entry and entity is still there |
| Dashboard card tests | Sorting, units, amount entry, and that outside text cannot become page code |
| Home Assistant validation | `hassfest`, Home Assistant's own checker |
| HACS validation | That HACS can install the repository |

Dependabot suggests updates monthly. `habluetooth` is pinned in `requirements_test.txt` only because the test package needs the exact version that matches its Home Assistant release, so update the two together.

## Never lose a plant

`tests/saved` holds what each released version really stored. `test_upgrade.py` loads every one of them with the current code.

- Do not edit those files. If a change breaks them, change the code.
- Give each new plant setting a default in `PLANT_DEFAULTS` in `coordinator.py`.
- After a release, capture it, and add its commit to the upgrade step in `ci.yml`:

```bash
python tests/live/upgrade.py --save COMMIT
```

## Releasing

Versions are `major.minor.patch`, such as 0.5.1.

- **Change the third number** for fixes, small additions and most updates. This is the default.
- **Change the second number** only for something big, such as a change to how plants are stored. Agree on it first.

For each release:

1. Set the version in both `manifest.json` and `const.py`. The second one makes browsers load the new card.
2. Push to `main` and wait for CI to pass.
3. Publish a GitHub release on that commit. The tag is the version alone, such as `0.5.1`. Add short notes on what changed for users.
4. Capture what the version stores, as described under [Never lose a plant](#never-lose-a-plant). This can go in with the next change.

Changes to only the docs or tests do not need a release.
