# Adding plants

Go to **Settings > Devices & services > Thirsty Garden > Add plant**.

```mermaid
flowchart TD
    Q["Type a name"] --> L["Built-in list<br/>157 plants, allows typos"]
    Q --> I["iNaturalist<br/>no key needed"]
    Q --> P["Perenual<br/>only with your free key"]
    L --> C["Pick the match"]
    I --> C
    P --> C
    C --> K{"Water figures known<br/>for this species?"}
    K -->|Yes| S["Use them"]
    K -->|No| R["Perenual rating, else closest<br/>relative, else plant family"]
    S --> D["Enter sun hours, soil, size"]
    R --> D
    D --> A["Plant added"]
```

If a lookup site is down, the built-in list still works. Generic types are at the bottom of the list for anything not found.

The plant's figures are stored when you add it, so nothing is looked up again later.

## Trees

Built-in trees include apple (with Granny Smith and Honeycrisp), pear, peach, apricot, plum, American plum, cherry, tart cherry, chokecherry, crabapple (with Prairifire), serviceberry, hawthorn, maple, oak, aspen, birch, linden, elm, ash, hackberry, honey locust, cottonwood, pine and spruce.

- **Enter the trunk diameter** if you can. Measure 6 inches (15 cm) above the ground, or 12 inches (30 cm) up for a trunk thicker than 4 inches (10 cm). Winter watering is then 10 gallons per inch of trunk, the rule used by [Colorado State University Extension](https://extension.colostate.edu/topic-areas/yard-garden/fall-and-winter-watering-7-211). Without it, the amount is estimated from the width.
- In the growing season, amounts still come from the weather, the soil and the width. The trunk rule is shown next to them for comparison.
- **Set the width of the tree today.** The form suggests a full-grown size, and gallons rise with the square of the width.
- Choose **Planted this season** for a new tree.
- Established trees need large amounts far apart. A drip line or soaker hose suits this better than a hose.

## Groups

For plants that are watered together, such as a hedge, add them once and set **Number of plants**. The group has one row, one status and one watering log.

```mermaid
flowchart LR
    A["Number of plants: 9<br/>Width of one plant: 8 ft"] --> B{"Space between plants<br/>less than their width?"}
    B -->|"No, or left at 0"| C["9 separate circles of soil"]
    B -->|"Yes, for example 4 ft"| D["One shared strip of soil<br/>so less water in total"]
    C --> E["Amount for the whole group,<br/>and per plant"]
    D --> E
```

- Width, trunk diameter, pot width and drip emitters are for **one** plant. Use the average.
- Amounts, hose time and what you log are for the **whole group**. Drip minutes are the time the line runs.
- Set the spacing for a hedge. Without it, overlapping plants are counted as if each had its own soil, which is too much water.
- Only group plants with the same kind, sun and soil.

## Settings

| Setting | Notes |
|---|---|
| Sun reaches it from / leaves it at | Direct sun around the summer solstice. The form shows the longest possible day at your location. See [Sun and shade](how-it-works.md#sun-and-shade) |
| Light during those hours | Open, lightly filtered, dappled or none |
| Where it grows | Ground, raised bed or pot |
| Number of plants, space between them | See [Groups](#groups) |
| Width of one plant, one pot | Pot width is used only for pots |
| Trunk diameter | Trees only. See [Trees](#trees) |
| Soil, age, mulch | |
| Water need | Leave on Automatic, or override it if the advice is always too much or too little |
| Sheltered from rain | For plants under eaves or a porch |
| Drip emitters, flow | Adds drip run time |

Change any of these later with the gear icon next to the plant.

## Your own plant list

Create `thirsty_garden_plants.json` in your config folder. An entry with the same name as a built-in plant replaces it. Anything left out uses a generic perennial. Changes apply to plants you add afterwards.

```json
[
  {"name": "Goji berry", "scientific": "Lycium barbarum", "kc": 0.5,
   "root_m": 0.6, "p": 0.5, "sun": "full", "spread_cm": 120}
]
```

| Field | Meaning | Range |
|---|---|---|
| `kc` | Water use compared with a grass reference: 0.15 cactus, 0.5 average shrub, 1.15 tomato | 0.02 to 2 |
| `root_m` | Root depth in metres | 0.05 to 5 |
| `p` | Share of soil water used before the plant suffers | 0.05 to 0.9 |
| `spread_cm` | Typical width | 1 to 5000 |
| `sun` | `full`, `part` or `shade` | |

Entries outside these ranges are skipped, with a message in the Home Assistant log.
