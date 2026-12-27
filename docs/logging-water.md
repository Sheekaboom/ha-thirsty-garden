# Logging water

Tap a plant on the card.

- **Watered fully** resets the plant to full.
- **Enter amount** records what you really gave: gallons (or liters), minutes by hose, or minutes on drip, and when.
- **Undo** removes the entry you just made.

```mermaid
flowchart TD
    A["You watered"] --> B{"The full amount?"}
    B -->|Yes| F["Watered fully"]
    B -->|No, or not sure| E["Enter amount and time"]
    F --> Z["Soil is full, dryness 0%"]
    E --> C{"More than the soil<br/>had room for?"}
    C -->|No| P["Dryness drops by<br/>what you gave"]
    C -->|Yes| X["Dryness 0%<br/>the extra drains away"]
    Z --> N["Next watering date moves"]
    P --> N
    X --> N
```

- **Gave less than advised:** the plant stays partly dry and comes due sooner.
- **Watered early:** only what the soil has room for counts, so the next date moves by less than after a full watering of a dry plant.
- **Forgot to log it:** set the time it happened. Water used since then is taken into account.

An entry from before the plant's last full soak, or from before the last watering you gave when adding it, has no effect. Times in the future are refused.

The log is kept for 92 days, up to 500 entries per plant.
