# Dashboard and automations

## Gardening page

The integration adds **Gardening** to the sidebar. It shows every plant, and administrators also get an **Edit plants** link. To hide it, turn off **Show Gardening in the sidebar** in the garden settings (the gear icon).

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
