"""
stats.py — Statistics tracker with JSON persistence
"""

import json
import threading
from datetime import date, datetime
from pathlib import Path

STATS_PATH = Path("stats_history.json")


class StatsTracker:
    def __init__(self):
        self._lock = threading.Lock()
        self._data = self._load()

    # ── Persistence ──────────────────────────────────────────────────────────

    def _load(self) -> dict:
        if STATS_PATH.exists():
            try:
                return json.loads(STATS_PATH.read_text())
            except Exception:
                pass
        return self._empty()

    def _save(self):
        try:
            STATS_PATH.write_text(json.dumps(self._data, indent=2))
        except Exception:
            pass

    @staticmethod
    def _empty() -> dict:
        return {
            "session": {
                "orders_seen":   0,
                "offered":       0,
                "skipped":       0,
                "offer_failed":  0,
                "revenue":       0.0,
                "started_at":    datetime.now().isoformat(),
            },
            "daily": {},   # keyed by YYYY-MM-DD
            "all_time": {
                "orders_seen":  0,
                "offered":      0,
                "skipped":      0,
                "revenue":      0.0,
            },
        }

    # ── Mutation helpers ─────────────────────────────────────────────────────

    def _today_key(self) -> str:
        return date.today().isoformat()

    def _ensure_today(self):
        key = self._today_key()
        if key not in self._data["daily"]:
            self._data["daily"][key] = {
                "orders_seen": 0,
                "offered":     0,
                "skipped":     0,
                "revenue":     0.0,
            }
        return key

    def increment(self, field: str, amount: int = 1):
        with self._lock:
            self._data["session"][field] = self._data["session"].get(field, 0) + amount
            today = self._ensure_today()
            if field in self._data["daily"][today]:
                self._data["daily"][today][field] += amount
            if field in self._data["all_time"]:
                self._data["all_time"][field] += amount
            self._save()

    def record(self, field: str, value):
        """Overwrite a session field (e.g. live order count)."""
        with self._lock:
            self._data["session"][field] = value

    def add_revenue(self, amount: float):
        with self._lock:
            self._data["session"]["revenue"]      = round(self._data["session"].get("revenue", 0) + amount, 2)
            today = self._ensure_today()
            self._data["daily"][today]["revenue"]  = round(self._data["daily"][today].get("revenue", 0) + amount, 2)
            self._data["all_time"]["revenue"]      = round(self._data["all_time"].get("revenue", 0) + amount, 2)
            self._save()

    def reset_session(self):
        with self._lock:
            self._data["session"] = {
                "orders_seen":  0,
                "offered":      0,
                "skipped":      0,
                "offer_failed": 0,
                "revenue":      0.0,
                "started_at":   datetime.now().isoformat(),
            }
            self._save()

    # ── Read ─────────────────────────────────────────────────────────────────

    def snapshot(self) -> dict:
        with self._lock:
            return json.loads(json.dumps(self._data))  # deep copy
