"""
config.py — Config loader with defaults and validation
"""

import json
import logging
from pathlib import Path

logger = logging.getLogger("rlbot.config")

CONFIG_PATH = Path("rlbot_config.json")

DEFAULT_CONFIG = {
    # ── Auth ──────────────────────────────────────────────────────────────
    # Paste your Eldorado.gg cookies from browser DevTools here.
    # DevTools → Application → Cookies → eldorado.gg
    "cookies": {
        # "session": "your-session-cookie-value",
        # "auth_token": "your-auth-token-value",
    },

    # ── Bot behaviour ─────────────────────────────────────────────────────
    "poll_interval_seconds": 30,     # how often to check for new orders
    "min_order_price": 5.0,          # skip orders with budget below this

    # ── Platforms accepted ────────────────────────────────────────────────
    # Leave empty [] to accept all platforms
    "platforms": ["PC", "PlayStation", "Xbox", "Switch"],

    # ── Queue types accepted ──────────────────────────────────────────────
    # Leave empty [] to accept all queue types
    "queue_types": [
        "Ranked Duel 1v1",
        "Ranked Doubles 2v2",
        "Ranked Standard 3v3",
    ],

    # ── Rank filters ──────────────────────────────────────────────────────
    # Orders outside this range are skipped
    "min_rank": "Gold 1",
    "max_rank": "Supersonic Legend",

    # ── Base pricing (USD per division) ───────────────────────────────────
    # Used when no custom rule matches.
    # Price = base_price_per_division × number_of_divisions
    "base_price_per_division": 2.50,

    # ── Queue multipliers ─────────────────────────────────────────────────
    # Applied on top of base price
    "queue_multipliers": {
        "Ranked Duel 1v1":       1.3,
        "Ranked Doubles 2v2":    1.0,
        "Ranked Standard 3v3":   1.2,
    },

    # ── Platform multipliers ──────────────────────────────────────────────
    "platform_multipliers": {
        "PC":          1.0,
        "PlayStation": 1.1,
        "Xbox":        1.1,
        "Switch":      1.2,
    },

    # ── Custom rules ──────────────────────────────────────────────────────
    # Rules are evaluated in order; the first match wins.
    # rank_from / rank_to support partial match (e.g. "Champion" matches all Champion ranks)
    "custom_rules": [
        {
            "name":       "Champion → GC any 2v2/PC flat rate",
            "rank_from":  "Champion",
            "rank_to":    "Grand Champion",
            "queue":      "Ranked Doubles 2v2",
            "platform":   "PC",
            "price":      10.0,
            "enabled":    True,
        },
        {
            "name":       "SSL boost premium",
            "rank_from":  "Grand Champion",
            "rank_to":    "Supersonic Legend",
            "queue":      "",
            "platform":   "",
            "price":      35.0,
            "enabled":    True,
        },
    ],

    # ── Dashboard ─────────────────────────────────────────────────────────
    "dashboard_port": 3000,
}


def load_config() -> dict:
    """Load config from file, falling back to defaults for missing keys."""
    if not CONFIG_PATH.exists():
        save_config(DEFAULT_CONFIG)
        logger.info(f"Created default config at {CONFIG_PATH}")
        return dict(DEFAULT_CONFIG)

    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            user_cfg = json.load(f)
        # Merge: defaults first, then user values override
        merged = dict(DEFAULT_CONFIG)
        merged.update(user_cfg)
        return merged
    except Exception as e:
        logger.error(f"Failed to load config: {e}. Using defaults.")
        return dict(DEFAULT_CONFIG)


def save_config(cfg: dict):
    """Persist config to JSON file."""
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
    except Exception as e:
        logger.error(f"Failed to save config: {e}")
