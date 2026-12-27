# How it works

Each plant is treated as a bucket of soil water. Weather empties the bucket, and rain and watering refill it. The method follows [FAO Irrigation and Drainage Paper 56](https://www.fao.org/4/x0490e/x0490e00.htm).

```mermaid
flowchart TD
    subgraph Out
        ET["Evaporation this hour<br/>temperature, humidity, wind, sun"] --> K["x plant's water use<br/>x season x mulch"]
    end
    subgraph In
        R["80% of rain<br/>(none if sheltered)"]
        G["Water you logged"]
    end
    K -->|empties| B[("Soil water within reach of the roots")]
    R -->|refills| B
    G -->|refills| B
    B --> D["Dryness %"]
    B -->|overflow| X["Drains away, not counted"]
```

The integration replays every hour since the plant was last known to be full, up to 92 days back. It does this every 30 minutes, so a changed setting or a late watering entry corrects the result straight away.

## Sun and shade

You enter when direct sun reaches the plant.

```mermaid
flowchart LR
    H{Inside the plant's<br/>sun hours?}
    H -->|Yes| F{Light during<br/>those hours}
    H -->|No| N["Diffuse sky light only"]
    F -->|Open sun| O["100% of direct sun"]
    F -->|Lightly filtered| L["70%"]
    F -->|Dappled| P["40%"]
    F -->|No direct sun| N
```

Shaded plants still lose water, because warm, dry or windy air dries them too.

## Size of the bucket

| Setting | Effect |
|---|---|
| Plant type | Root depth, and how dry the plant can get before it suffers |
| Soil | Sand holds about half as much water as loam |
| Plant width | Sets the area of soil, and so the gallons |
| Pot | Uses the pot's size, so pots dry out much faster |
| Age | Seedlings and new plants have shallow roots, so they need smaller, more frequent watering |

## Colour and status

```mermaid
flowchart TD
    D["Dryness"] --> A{"Below 60%"}
    A -->|Yes| OK["Fine for now (green)"]
    A -->|No| B{"Below 100%"}
    B -->|Yes| SO["Getting dry (yellow to orange)"]
    B -->|No| C{"Well past 100%"}
    C -->|No| WA["Needs water (red)"]
    C -->|Yes| UR["Overdue (red)"]
    SO --> R{"Enough rain forecast<br/>in 48 hours?"}
    WA --> R
    R -->|Yes| WR["Wait: rain expected"]
    OK --> F{"Next 24 hours all<br/>below 4 °C (40 °F)?"}
    SO --> F
    WA --> F
    UR --> F
    F -->|Yes| WC["Wait: too cold to water"]
```

100% means the plant has used the water it can reach easily, not that the soil is bone dry. An overdue plant is never told to wait for rain. "Too cold" applies to every plant, whatever its dryness.

## How much to give

```mermaid
flowchart LR
    M["Missing water<br/>depth x area"] --> D["÷ 0.90<br/>drip efficiency"]
    M --> H["÷ 0.75<br/>hose efficiency"]
    D --> G["Gallons at the base"]
    G --> T["Drip run time<br/>if you entered emitters"]
    H --> S["÷ your hose flow<br/>= hose time"]
```

Amounts are shown as a range of 20% either side. To get hose time right, time how long your hose takes to fill a 5-gallon bucket and enter the flow in the garden settings: 60 seconds is 5 gallons a minute.

## Season

Growth slows as the average temperature over the last week falls from 12 °C (54 °F) to 4 °C (39 °F). At the bottom, evergreens use 60% of their normal water and other plants 30%.

## Accuracy

Water-use figures for most crops, fruit and lawns follow the FAO-56 tables. Figures for ornamentals, shade trees, most herbs and native plants are estimates. The screen for adding a plant shows which kind you have.
