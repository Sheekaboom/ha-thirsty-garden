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

You enter when direct sun reaches the plant around the **summer solstice**, the longest day of the year (June 21 north of the equator, December 21 south of it). The form shows the most sun your location can get on that day, and when the sun rises and sets.

The times are kept as a share of the day, so a plant with sun "from sunrise until noon" gets exactly that in every season, however short the day and whether or not the clocks have changed. A rough guess is fine.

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
    SO --> F{"Next 24 hours all below 4.4 °C (40 °F),<br/>frozen soil, or snow cover?"}
    WA --> F
    UR --> F
    F -->|Yes| WC["Wait: too cold, or snow"]
```

100% means the plant has used the water it can reach easily, not that the soil is bone dry. An overdue plant is never told to wait for rain. Dormant plants follow the rules under [Seasons and dormancy](#seasons-and-dormancy).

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

## Seasons and dormancy

The time of year (day length at your home) and the weather of the last three weeks decide whether plants are growing or dormant.

```mermaid
flowchart TD
    A{"Last 3 weeks averaged<br/>below 4 °C (39 °F)?"}
    A -->|Yes| D["Dormant"]
    A -->|No| B{"Days shorter than 11.5 hours,<br/>and below 7 °C (45 °F)?"}
    B -->|Yes| D
    B -->|No| G["Growing: speeds up as the last week<br/>warms from 4 to 12 °C (39 to 54 °F)"]
    D --> T{"Which kind of plant?"}
    T -->|"Vegetable, annual, soft herb,<br/>tropical, succulent"| N["No water needed<br/>grey, bottom of the list"]
    T -->|"Tree, shrub, vine, perennial,<br/>lawn, groundcover, evergreen herb"| W{"Long enough since enough rain,<br/>melted snow or watering?"}
    W -->|No| R["Resting, green to orange"]
    W -->|Yes| H{"Above 4.4 °C (40 °F) today, no snow<br/>cover, soil not frozen, no rain due?"}
    H -->|Yes| Y["Winter watering"]
    H -->|No| Z["Wait"]
```

A few warm days in January do not wake plants up, because the three-week average stays cold. Where winters are mild, nothing goes dormant and watering carries on as usual.

### Winter watering

Roots of trees, shrubs, perennials and lawns can dry out and die in a dry winter, even though the plant is dormant. The rules follow [Colorado State University Extension](https://extension.colostate.edu/topic-areas/yard-garden/fall-and-winter-watering-7-211):

| | |
|---|---|
| Established plants that lose their leaves | After 28 dry days |
| Evergreens, seedlings and plants added this season | After 15 dry days |
| What resets the count | About 12 mm (half an inch) of rain or melted snow, or most of a winter watering |
| Amount for shrubs, perennials and lawns | 25 mm (1 inch) over the plant's width: about 5 gallons for a 3 ft shrub, 19 for a 6 ft one |
| Amount for trees | 10 gallons per inch of trunk diameter. If you did not enter it, about 4.5 gallons per foot of width |

For a dormant plant, **Dryness** shows how much of that dry spell has passed, not how dry the soil is.

## Accuracy

Water-use figures for most crops, fruit and lawns follow the FAO-56 tables. Figures for ornamentals, shade trees, most herbs and native plants are estimates. The screen for adding a plant shows which kind you have.
