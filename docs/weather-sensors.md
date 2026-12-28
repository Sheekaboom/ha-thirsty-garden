# Weather sensors

Nothing has to be set up. For each reading, the first of these that is available is used:

1. A sensor you chose yourself
2. [Backyard Weather](https://github.com/Sheekaboom/ha-backyard-weather), if it is installed
3. [Open-Meteo](https://open-meteo.com), online

```mermaid
flowchart TD
    A["One reading, one hour<br/>for example rain, 2 to 3 pm"] --> B{"Did you choose<br/>a sensor for it?"}
    B -->|Yes| C{"Did it record<br/>this hour?"}
    B -->|No| D{"Backyard Weather installed,<br/>and this reading ticked?"}
    D -->|Yes| C
    D -->|No| O["Use Open-Meteo"]
    C -->|Yes| L["Use the sensor"]
    C -->|No| O
    L --> M["Water model"]
    O --> M
```

Hours from before a sensor existed come from Open-Meteo, so there is no waiting for history to build up.

## Change the sources

Go to **Settings > Devices & services > Thirsty Garden** and use the gear icon.

- **Use from Backyard Weather:** all six readings are ticked. Untick one to take it from Open-Meteo. This only appears while Backyard Weather is installed.
- **Sensor boxes:** leave them empty for the default, or choose a sensor to replace that reading.

Backyard Weather is found by itself within 30 minutes of being added, even if you renamed its sensors.

| Sensor | Requirement | Used for |
|---|---|---|
| Outdoor temperature | Any temperature unit | Evaporation, season, cold hold |
| Outdoor humidity | % | Evaporation |
| Wind speed | Any speed unit | Evaporation |
| Rain gauge | Running total (may reset daily) or a rate | Refill |
| UV index | Number | Scales modelled sunlight up or down |
| Solar radiation | W/m² | Same, and used instead of UV when both are set |

Forecasts always come from Open-Meteo.

Rain gauges miss most snow. When it is colder than 1.5 °C (35 °F), the larger of your gauge and Open-Meteo is used.

## State class

Every sensor needs a `state_class`, because that is what makes Home Assistant keep hourly history. Most weather station integrations set it. For a template or MQTT sensor, add `state_class: measurement`, or `state_class: total_increasing` for a rain total. The settings screen refuses sensors without one.

## Check that they are being used

Open the **Garden** device and look at **Weather source**. Its attributes show, for each sensor, how many of the last 24 hours were used.

| State | Meaning |
|---|---|
| Online only | No sensors in use |
| Your sensors, then online | Every sensor in use has recent readings |
| Some sensors have no recent data | At least one has none. This is normal for the first hour or two |
