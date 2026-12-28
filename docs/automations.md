# Dashboard and automations

## Gardening page

The integration adds **Gardening** to the sidebar. It shows the measurements the advice is based on, then every plant. Administrators also get an **Edit plants** link.

| Measurement | Meaning |
|---|---|
| Rain | Last 7 days, and what is likely in the next 2 |
| Evaporation | Water a well-watered lawn in the open would have used in the last 24 hours. Each plant's use is worked out from this |
| Temperature | Lowest and highest in the last 24 hours, and the 3-week average that decides dormancy |
| Sun | Peak UV index, and the length of the day |
| Air | Average humidity and wind |
| Season | Growing or dormant, with soil temperature and any snow cover |

The line below them says which readings came from your own sensors. The same numbers, in metric units, are in the `weather_24h` attribute of **Plants needing water**. To show them on the dashboard card too, add `weather: true` to it.

To hide the page, turn off **Show Gardening in the sidebar** in the garden settings (the gear icon).

If another page already uses the address `/gardening`, that page is left alone and a warning is written to the log.

## Card

The same list is available as a card for your other dashboards. Choose **Add card > Thirsty Garden**, or add it by hand:

```yaml
type: custom:thirsty-garden-card
title: Thirsty Garden
sort: dry_first        # or green_first
```

## Entities

Each plant has **Needs water**, **Dryness**, **Water amount** (drip), **Hose time**, **Next watering** and a **Watered fully** button. The Garden device has **Plants needing water**, with the names in its `plants` attribute, and **Weather source**.

## Morning reminder

```yaml
triggers:
  - trigger: time
    at: "07:00:00"
conditions:
  - condition: numeric_state
    entity_id: sensor.garden_plants_needing_water
    above: 0
actions:
  - action: notify.notify
    data:
      message: "Water today: {{ state_attr('sensor.garden_plants_needing_water', 'plants') | join(', ') }}"
```

## Smart valve

```mermaid
sequenceDiagram
    participant T as Thirsty Garden
    participant A as Your automation
    participant V as Valve
    T->>A: Needs water turns on
    A->>V: Open
    A->>A: Wait for the drip time
    A->>V: Close
    A->>T: log_watering, with minutes or gallons
    T->>T: Needs water turns off
```

Thirsty Garden never opens a valve itself. After your automation waters a plant, tell it:

```yaml
actions:
  - action: thirsty_garden.log_watering
    data:
      device_id: YOUR_PLANT_DEVICE
      drip_minutes: 45
```

Give one of `gallons`, `liters`, `hose_minutes` or `drip_minutes`, or leave them all out for a full soak. `watered_at` is optional. `thirsty_garden.undo_watering` removes the last entry.

Always give a valve its own maximum run time as a safeguard, in case Home Assistant stops while it is open.
