# RLBOT — Rocket League Auto-Offer Engine

Automatically monitors and offers on Rocket League boosting orders on Eldorado.gg.

## Quick Start

1. **Install Python 3.10+** from python.org
2. **Install dependencies:**
   ```
   pip install flask requests
   ```
3. **Double-click `START.bat`** (Windows) or run:
   ```
   python main.py
   ```
4. **Open** http://localhost:3000 in your browser
5. **Add your cookies** in Settings → Eldorado.gg Cookies

---

## Getting Your Eldorado.gg Cookies

1. Log in to eldorado.gg in Chrome
2. Press **F12** → Application → Cookies → https://www.eldorado.gg
3. Copy the cookie names and values you see
4. Paste them as JSON in the dashboard Settings tab:
   ```json
   {
     "session": "your-session-value",
     "auth_token": "your-token-value"
   }
   ```

---

## Project Structure

```
rlbot/
├── main.py          ← Entry point / CLI banner
├── bot.py           ← Core bot engine (polling, filtering, offering)
├── server.py        ← Flask web server + REST API
├── config.py        ← Config loader/saver
├── pricing.py       ← Price calculation engine
├── stats.py         ← Statistics tracker
├── templates/
│   └── index.html   ← Dashboard UI
├── rlbot_config.json   ← Your settings (auto-created)
├── stats_history.json  ← Persistent stats (auto-created)
├── requirements.txt
└── START.bat        ← Windows launcher
```

---

## Configuration (rlbot_config.json)

All settings are manageable from the dashboard. Key fields:

| Field | Description |
|---|---|
| `cookies` | Your Eldorado.gg session cookies |
| `platforms` | Accepted platforms (PC, PlayStation, Xbox, Switch) |
| `queue_types` | Accepted queue types |
| `min_rank` / `max_rank` | Rank filter range |
| `base_price_per_division` | USD per rank division for auto-pricing |
| `queue_multipliers` | Per-queue price multiplier |
| `platform_multipliers` | Per-platform price multiplier |
| `custom_rules` | Override rules (first match wins) |
| `poll_interval_seconds` | How often to check for new orders |
| `min_order_price` | Skip orders with budget below this |

---

## Notes

- The bot only offers on **new** orders it hasn't seen this session.
- Custom rules support **partial rank matching**: `"Champion"` matches Champion 1/2/3.
- Stats reset on session but accumulate in `stats_history.json`.
