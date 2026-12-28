<img src="docs/images/icon.svg" alt="" width="96">

# Thirsty Garden

[![CI](https://github.com/sheekaboom/ha-thirsty-garden/actions/workflows/ci.yml/badge.svg)](https://github.com/sheekaboom/ha-thirsty-garden/actions/workflows/ci.yml)

A Home Assistant integration that tells you which outdoor plants need water, and how much, from recent weather, the type of plant and the sun it gets.

<img src="docs/images/card.png" alt="Gardening page with weather measurements above a list of plants colored from red to green" width="320">

## Features

| Feature | How it works |
|---|---|
| Plants listed from red (dry) to green (fine) | [How dryness is worked out](docs/how-it-works.md) |
| How much to give, in gallons by drip or minutes by hose | [How amounts are worked out](docs/how-it-works.md#how-much-to-give) |
| 157 built-in plants and trees, plus online lookup | [Adding plants](docs/plants.md) |
| A Gardening page in the sidebar, with the key weather measurements | [Dashboard and automations](docs/automations.md) |
| Hedges and other groups as one entry, and trunk size for trees | [Groups](docs/plants.md#groups), [trees](docs/plants.md#trees) |
| Knows the season: dormancy in cold winters, and a drink for trees in dry ones | [Seasons and dormancy](docs/how-it-works.md#seasons-and-dormancy) |
| Uses [Backyard Weather](https://github.com/Sheekaboom/ha-backyard-weather) if installed, or any sensors you choose | [Weather sensors](docs/weather-sensors.md) |
| Record what you really gave, and when | [Logging water](docs/logging-water.md) |
| Reminders and smart valves | [Dashboard and automations](docs/automations.md) |

Also: [privacy and security](docs/privacy-and-security.md), and [development and tests](docs/development.md).

```mermaid
flowchart LR
    Y[Backyard Weather] --> M
    W[Online weather] --> M[Water model]
    S[Other sensors you choose] --> M
    P[Plant type, sun, soil, size] --> M
    L[Water you logged] --> M
    M --> C[Gardening page: red to green]
    M --> A[Gallons and hose time]
    M --> E[Entities for automations]
```

## Install

**From the Marketplace (or HACS, on versions that have it instead)**

1. In **Settings > Marketplace**, add `https://github.com/sheekaboom/ha-thirsty-garden` as a custom repository, type **Integration**.
2. Download **Thirsty Garden** and restart Home Assistant.

**By hand**

Copy `custom_components/thirsty_garden` into the `custom_components` folder inside your Home Assistant config folder, then restart.

**Then, either way**

1. Go to **Settings > Devices & services > Add integration** and choose **Thirsty Garden**.
2. Choose **Add plant** for each plant.
3. Open **Gardening** in the sidebar. If it is missing, reload the browser page.

Tested on Home Assistant 2026.10.4 and 2026.12.3.

## Limits

- Amounts are estimates. Check the soil by hand for the first couple of weeks, then correct any plant that is off under **Edit plant > Water need**.
- Indoor plants are not supported, because the model uses outdoor weather.
- Open-Meteo's free service is for non-commercial use.

## License

[MIT](LICENSE)
