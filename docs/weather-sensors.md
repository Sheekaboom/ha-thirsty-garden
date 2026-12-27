# Weather sensors

Nothing is required. Weather comes from [Open-Meteo](https://open-meteo.com) until you add your own sensors.

Choose sensors when you add the integration, or later under **Settings > Devices & services > Thirsty Garden**, using the gear icon.

```mermaid
flowchart TD
    O["Open-Meteo<br/>past 92 days, next 8 days"] --> H["Hour-by-hour weather"]
    H --> Q{"Did your sensor<br/>record this hour?"}
    S["Your sensor's hourly history<br/>in Home Assistant"] --> Q
    Q -->|Yes| L["Use your reading"]
    Q -->|No| K["Keep the online value"]
    L --> M["Water model"]
    K --> M
```

| Sensor | Requirement | Used for |
|---|---|---|
| Outdoor temperature | Any temperature unit | Evaporation, season, cold hold |
| Outdoor humidity | % | Evaporation |
| Wind speed | Any speed unit | Evaporation |
| Rain gauge | Running total (may reset daily) or a rate | Refill |
| UV index | Number | Scales modelled sunlight up or down |
| Solar radiation | W/m² | Same, and used instead of UV when both are set |

Forecasts always come from Open-Meteo.

## State class

Every sensor needs a `state_class`, because that is what makes Home Assistant keep hourly history. Most weather station integrations set it. For a template or MQTT sensor, add `state_class: measurement`, or `state_class: total_increasing` for a rain total. The settings screen refuses sensors without one.

## Check that they are being used

Open the **Garden** device and look at **Weather source**. Its attributes show, for each sensor, how many of the last 24 hours were used.

| State | Meaning |
|---|---|
| Online only | No sensors chosen |
| Your sensors, then online | Every chosen sensor has recent readings |
| Some sensors have no recent data | At least one has none. This is normal for the first hour or two |
