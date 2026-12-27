# Thirsty Garden

[![CI](https://github.com/sheekaboom/ha-thirsty-garden/actions/workflows/ci.yml/badge.svg)](https://github.com/sheekaboom/ha-thirsty-garden/actions/workflows/ci.yml)

A Home Assistant integration that tells you which outdoor plants need water, and how much, from recent weather, the type of plant and the sun it gets.

<img src="docs/images/card.png" alt="Dashboard card listing plants from red to green, with one opened to show gallons and hose time" width="320">

## Features

| Feature | How it works |
|---|---|
| Plants listed from red (dry) to green (fine) | [How dryness is worked out](docs/how-it-works.md) |
| How much to give, in gallons by drip or minutes by hose | [How amounts are worked out](docs/how-it-works.md#how-much-to-give) |
| 157 built-in plants and trees, plus online lookup | [Adding plants](docs/plants.md) |
| Uses your own weather sensors, set up on screen | [Weather sensors](docs/weather-sensors.md) |
| Record what you really gave, and when | [Logging water](docs/logging-water.md) |
| Reminders and smart valves | [Dashboard and automations](docs/automations.md) |

Also: [privacy and security](docs/privacy-and-security.md), and [development and tests](docs/development.md).

```mermaid
flowchart LR
    W[Online weather] --> M[Water model]
    S[Your sensors] --> M
    P[Plant type, sun, soil, size] --> M
    L[Water you logged] --> M
    M --> C[Card: red to green]
    M --> A[Gallons and hose time]
    M --> E[Entities for automations]
```

## Install

**With HACS**

1. In HACS, open the three-dot menu and choose **Custom repositories**.
2. Paste `https://github.com/sheekaboom/ha-thirsty-garden`, set the type to **Integration**, and add it.
3. Search HACS for **Thirsty Garden**, download it, and restart Home Assistant.

**By hand**

Copy `custom_components/thirsty_garden` into the `custom_components` folder inside your Home Assistant config folder, then restart.

**Then, either way**

1. Go to **Settings > Devices & services > Add integration** and choose **Thirsty Garden**.
2. Choose **Add plant** for each plant.
3. Edit a dashboard, choose **Add card**, and pick **Thirsty Garden**. If it is not listed, reload the browser page, or add a manual card with `type: custom:thirsty-garden-card`.

Tested on Home Assistant 2026.10.4.

## Limits

- Amounts are estimates. Check the soil by hand for the first couple of weeks, then correct any plant that is off under **Edit plant > Water need**.
- Indoor plants are not supported, because the model uses outdoor weather.
- Open-Meteo's free service is for non-commercial use.
