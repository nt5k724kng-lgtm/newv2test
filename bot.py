"""
bot.py — Core bot engine for Eldorado.gg auto-offer
Monitors new Rocket League boosting orders and sends offers automatically.
"""

import time
import json
import logging
import threading
import queue
import requests
from datetime import datetime
from pathlib import Path
from typing import Optional

from config import load_config
from stats import StatsTracker
from pricing import PriceEngine

logger = logging.getLogger("rlbot.engine")

# ── Eldorado endpoints ────────────────────────────────────────────────────────
BASE_URL       = "https://www.eldorado.gg"
ORDERS_URL     = f"{BASE_URL}/api/boostingOffers/boostingRequests"
ORDERS_PARAMS  = {"game": "rocket-league", "status": "open"}
OFFER_URL      = f"{BASE_URL}/api/boostingOffers/{{order_id}}/offer"
MESSAGE_URL    = f"{BASE_URL}/api/boostingOffers/{{order_id}}/message"
SESSION_URL    = f"{BASE_URL}/api/auth/session"

HEADERS_BASE = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept":             "application/json, text/plain, */*",
    "Accept-Language":    "en-US,en;q=0.9",
    "Accept-Encoding":    "gzip, deflate, br",
    "Referer":            f"{BASE_URL}/seller/orders",
    "Origin":             BASE_URL,
    "sec-ch-ua":          '"Chromium";v="124", "Google Chrome";v="124", "Not-A.Brand";v="99"',
    "sec-ch-ua-mobile":   "?0",
    "sec-ch-ua-platform": '"Windows"',
    "sec-fetch-dest":     "empty",
    "sec-fetch-mode":     "cors",
    "sec-fetch-site":     "same-origin",
    "Connection":         "keep-alive",
}

# Rank name → numeric tier (higher = better rank)
RANK_ORDER = {
    "Bronze 1": 1, "Bronze 2": 2, "Bronze 3": 3,
    "Silver 1": 4, "Silver 2": 5, "Silver 3": 6,
    "Gold 1":   7, "Gold 2":   8, "Gold 3":   9,
    "Platinum 1": 10, "Platinum 2": 11, "Platinum 3": 12,
    "Diamond 1":  13, "Diamond 2":  14, "Diamond 3":  15,
    "Champion 1": 16, "Champion 2": 17, "Champion 3": 18,
    "Grand Champion 1": 19, "Grand Champion 2": 20, "Grand Champion 3": 21,
    "Supersonic Legend": 22,
}


class EldoradoSession:
    """Manages authenticated session to Eldorado.gg."""

    def __init__(self, cookies: dict):
        self.session = requests.Session()
        self.session.headers.update(HEADERS_BASE)
        # Load cookies from config (grab from browser DevTools → Application → Cookies)
        for name, value in cookies.items():
            self.session.cookies.set(name, value, domain="eldorado.gg")
        self._token: Optional[str] = None

    def refresh_token(self) -> bool:
        """Estrai il JWT direttamente dal cookie __Host-EldoradoIdToken (come fa il bot originale)."""
        import base64, json as _json
        try:
            # Il token JWT sta nel cookie __Host-EldoradoIdToken
            jwt = (
                self.session.cookies.get("__Host-EldoradoIdToken", domain="eldorado.gg") or
                self.session.cookies.get("__Host-EldoradoIdToken") or
                ""
            )
            if jwt:
                # Decodifica il payload (parte centrale del JWT)
                b64 = jwt.split(".")[1]
                # Padding
                b64 += "=" * (-len(b64) % 4)
                payload = _json.loads(base64.b64decode(b64))
                # Usa il JWT grezzo come Bearer token
                self.session.headers["Authorization"] = f"Bearer {jwt}"
                self.session.headers["X-XSRF-TOKEN"]  = jwt
                self._token = jwt
                mins_left = max(0, round((payload.get("exp", 0) - __import__("time").time()) / 60))
                logger.info(f"Token JWT trovato, scade tra {mins_left} minuti")
                return True
            else:
                logger.warning("Cookie __Host-EldoradoIdToken non trovato — sei loggato su eldorado.gg?")
                return False
        except Exception as e:
            logger.warning(f"Token refresh fallito: {e}")
            return False

    def get_orders(self, params: dict = None) -> list[dict]:
        """Fetch current open boosting orders."""
        try:
            merged_params = {**ORDERS_PARAMS, **(params or {})}
            r = self.session.get(ORDERS_URL, params=merged_params, timeout=15)
            r.raise_for_status()
            data = r.json()
            logger.info(f"Orders API risposta keys: {list(data.keys()) if isinstance(data, dict) else type(data).__name__}")
            # Prova tutti i possibili formati di risposta eldorado.gg
            if isinstance(data, list):
                return data
            return (
                data.get("boostingRequests") or
                data.get("requests") or
                data.get("orders") or
                data.get("data") or
                data.get("items") or
                []
            )
        except Exception as e:
            logger.error(f"Failed to fetch orders: {e}")
            return []

    def send_offer(self, order_id: str, price: float) -> bool:
        """Send a price offer on an order."""
        try:
            payload = {"price": round(price, 2), "currency": "USD"}
            url = OFFER_URL.format(order_id=order_id)
            r = self.session.post(url, json=payload, timeout=10)
            return r.ok
        except Exception as e:
            logger.error(f"Offer failed for {order_id}: {e}")
            return False

    def send_message(self, order_id: str, message: str) -> bool:
        """Send a message to an order's customer."""
        try:
            url = MESSAGE_URL.format(order_id=order_id)
            r = self.session.post(url, json={"message": message}, timeout=10)
            return r.ok
        except Exception as e:
            logger.error(f"Message failed for {order_id}: {e}")
            return False


class BotEngine:
    """Main bot loop: poll → filter → offer."""

    def __init__(self):
        self.config      = load_config()
        self.stats       = StatsTracker()
        self.pricing     = PriceEngine(self.config)
        self.session: Optional[EldoradoSession] = None
        self._running    = False
        self._thread: Optional[threading.Thread] = None
        self._seen_ids: set[str] = set()
        self._lock            = threading.Lock()
        self._order_queue     = queue.Queue()
        self._last_direct_fetch = 0.0

        # Live activity log (last 200 entries)
        self.activity_log: list[dict] = []

    # ── Control ──────────────────────────────────────────────────────────────

    def start(self) -> bool:
        if self._running:
            return False
        # Rileggi sempre dal disco — i cookie arrivano dall'estensione dopo l'avvio
        cfg = load_config()
        self.config = cfg

        # Supporta sia il nuovo formato cookie_string che il vecchio cookies dict
        has_auth = (
            cfg.get("cookie_string") or
            cfg.get("cookies") or
            cfg.get("_ext_cookies")
        )
        if not has_auth:
            logger.error("No session captured yet — open eldorado.gg with the extension active.")
            return False

        # Costruisci dict cookies dal cookie_string se disponibile
        cookie_string = cfg.get("cookie_string", "")
        if cookie_string:
            cookies = {}
            for pair in cookie_string.split(";"):
                pair = pair.strip()
                if "=" in pair:
                    k, _, v = pair.partition("=")
                    cookies[k.strip()] = v.strip()
        else:
            cookies = cfg.get("cookies") or cfg.get("_ext_cookies") or {}

        self.session = EldoradoSession(cookies)
        self.session.refresh_token()

        self._running = True
        self._thread  = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        logger.info("Bot avviato con successo.")
        return True

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=5)
        logger.info("Bot stopped.")

    @property
    def is_running(self) -> bool:
        return self._running

    # ── Main loop ────────────────────────────────────────────────────────────

    def _loop(self):
        # La richiesta ordini viene fatta dall'estensione Chrome (che gira nel browser
        # con tutti i cookie giusti) e mandata a /api/extension/orders.
        # Il loop Python aspetta quegli ordini dalla coda invece di fare richieste dirette.
        logger.info("Bot in attesa ordini dall'estensione Chrome...")
        logger.info("Assicurati che l'estensione sia attiva su eldorado.gg")

        while self._running:
            # Svuota la coda ordini in arrivo dall'estensione
            while not self._order_queue.empty():
                try:
                    order = self._order_queue.get_nowait()
                    self._process_order(order)
                except Exception:
                    pass

            time.sleep(2)

    def _process_order(self, order: dict):
        order_id = str(order.get("id") or order.get("_id") or "")
        if not order_id:
            return

        # Skip already-seen orders
        with self._lock:
            if order_id in self._seen_ids:
                return
            self._seen_ids.add(order_id)

        self.stats.increment("orders_seen_total")

        # ── Parse order fields (struttura notifiche eldorado.gg) ────────────
        platform   = (order.get("platform") or "").strip()
        queue_type = (order.get("queue") or order.get("queueType") or "").strip()
        rank_from  = (order.get("currentRank") or order.get("rankFrom") or "")
        rank_to    = (order.get("desiredRank") or order.get("rankTo") or "")
        budget     = float(order.get("budget") or order.get("price") or 0)
        category   = order.get("category") or "Rank Boost"
        buyer      = order.get("buyerUsername") or ""

        logger.info(f"Ordine {order_id}: [{category}] {rank_from} -> {rank_to} | {queue_type} | {platform} | buyer={buyer}")

        # Salta Custom Request — niente rank, non possiamo calcolare prezzo
        if category == "Custom Request" and not rank_from:
            self._log_activity(order_id, "SKIPPED", rank_from, rank_to, reason="Custom Request - no rank info")
            self.stats.increment("skipped")
            return

        # ── Apply filters ─────────────────────────────────────────────────
        skip_reason = self._should_skip(platform, queue_type, rank_from, rank_to, budget)
        if skip_reason:
            self._log_activity(order_id, "SKIPPED", rank_from, rank_to, reason=skip_reason)
            self.stats.increment("skipped")
            return

        # ── Calculate our offer price ─────────────────────────────────────
        offer_price = self.pricing.calculate(rank_from, rank_to, queue_type, platform)
        if offer_price is None:
            self._log_activity(order_id, "SKIPPED", rank_from, rank_to, reason="No price rule matched")
            self.stats.increment("skipped")
            return

        # Respect customer budget
        if budget > 0 and offer_price > budget:
            offer_price = budget

        # ── Send offer ────────────────────────────────────────────────────
        success = self.session.send_offer(order_id, offer_price)
        if success:
            self.stats.increment("offered")
            self.stats.add_revenue(offer_price)
            self._log_activity(order_id, "OFFERED", rank_from, rank_to, price=offer_price)
            logger.info(f"✓ Offered ${offer_price:.2f} on order {order_id} ({rank_from} → {rank_to})")
        else:
            self._log_activity(order_id, "OFFER_FAILED", rank_from, rank_to, price=offer_price)
            logger.warning(f"✗ Offer failed on order {order_id}")

    # ── Filtering logic ───────────────────────────────────────────────────────

    def _should_skip(self, platform, queue_type, rank_from, rank_to, budget) -> Optional[str]:
        cfg = self.config

        # Platform filter
        allowed_platforms = cfg.get("platforms", [])
        if allowed_platforms and platform.lower() not in [p.lower() for p in allowed_platforms]:
            return f"Platform '{platform}' not in accepted list"

        # Queue type filter
        allowed_queues = cfg.get("queue_types", [])
        if allowed_queues and queue_type.lower() not in [q.lower() for q in allowed_queues]:
            return f"Queue '{queue_type}' not accepted"

        # Rank range filter
        tier_from = RANK_ORDER.get(rank_from, 0)
        tier_to   = RANK_ORDER.get(rank_to,   0)
        min_rank  = RANK_ORDER.get(cfg.get("min_rank", ""), 0)
        max_rank  = RANK_ORDER.get(cfg.get("max_rank", ""), 99)

        if tier_from and tier_from < min_rank:
            return f"Starting rank '{rank_from}' below minimum"
        if tier_to and tier_to > max_rank:
            return f"Target rank '{rank_to}' above maximum"

        # Minimum budget
        min_budget = cfg.get("min_order_price", 0)
        if budget > 0 and budget < min_budget:
            return f"Budget ${budget:.2f} below minimum ${min_budget:.2f}"

        return None

    # ── Activity log ─────────────────────────────────────────────────────────

    def _log_activity(self, order_id, action, rank_from, rank_to, price=None, reason=None):
        entry = {
            "time":      datetime.now().strftime("%H:%M:%S"),
            "order_id":  order_id,
            "action":    action,
            "rank_from": rank_from,
            "rank_to":   rank_to,
            "price":     price,
            "reason":    reason,
        }
        with self._lock:
            self.activity_log.insert(0, entry)
            if len(self.activity_log) > 200:
                self.activity_log.pop()

    def get_activity(self, limit=50) -> list[dict]:
        with self._lock:
            return self.activity_log[:limit]

    def reload_config(self):
        self.config  = load_config()
        self.pricing = PriceEngine(self.config)
        logger.info("Config reloaded.")
