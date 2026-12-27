# Privacy and security

```mermaid
flowchart LR
    subgraph Home["Your Home Assistant"]
        T["Thirsty Garden"]
        D["Plants, watering log,<br/>sensor readings, API key"]
        T --- D
    end
    subgraph Browser["Your browser"]
        C["Card"]
    end
    T -->|"location rounded to about 1 km"| O["Open-Meteo"]
    T -->|"plant name you search for"| I["iNaturalist"]
    T -->|"plant name and your key,<br/>only if you add one"| P["Perenual"]
    C -->|"plant photo request"| X["iNaturalist photo server"]
    T --> C
```

| What | Where it goes |
|---|---|
| Home location | Open-Meteo, rounded to two decimals. Never written to the log or shown on an entity |
| Plant searches | iNaturalist, and Perenual if you added a key, only while you add a plant |
| Plant photos | Your browser loads openly licensed photos from iNaturalist, without telling it your Home Assistant address |
| Sensor readings, plants, watering log | Stay in Home Assistant |
| Perenual key | Stored in Home Assistant's own settings storage, which is not encrypted, as for other integrations. Anyone with your config folder or an unencrypted backup can read it |

As with any web request, each of these services sees your public IP address. There is no analytics or tracking.

## Safeguards

- All online requests use HTTPS, and a request carrying a key never follows a redirect.
- Online text is length-limited, and web addresses must be `http` or `https`. The card escapes everything it displays.
- Watering amounts must be real numbers within limits, and future times are refused.
- Mistakes in your own plant file are skipped and cannot stop the other plants.
- The integration installs no extra Python packages.
- It cannot control valves or any other device.
- The automated tests cover each of these, and scan the repository for keys, tokens, private addresses and real config files.

Any Home Assistant user who can call actions can log or undo watering.

## Report a problem

For anything sensitive, use **Security > Report a vulnerability** on the GitHub repository if it is available, not a public issue. Before posting logs or screenshots anywhere, check them for names and places you would rather keep private.
