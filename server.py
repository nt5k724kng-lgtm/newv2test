"""
server.py — Flask web server exposing the dashboard and REST API
"""

import logging
import threading
from flask import Flask, jsonify, request, send_from_directory
from pathlib import Path

from bot import BotEngine
from config import load_config, save_config
from pricing import ALL_RANKS, PriceEngine

logger = logging.getLogger("rlbot.server")

app  = Flask(__name__, static_folder="static", template_folder="templates")
_bot = BotEngine()


# ── CORS — allow Chrome extension and localhost to call the API ───────────────
@app.after_request
def add_cors(response):
    origin = request.headers.get("Origin", "")
    if origin.startswith("chrome-extension://") or "localhost" in origin or origin == "":
        allowed_origin = origin if origin else "*"
        response.headers["Access-Control-Allow-Origin"]  = allowed_origin
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
        response.headers["Access-Control-Allow-Credentials"] = "true"
    return response

@app.route("/api/<path:path>", methods=["OPTIONS"])
def options_handler(path):
    response = jsonify({"ok": True})
    origin = request.headers.get("Origin", "*")
    response.headers["Access-Control-Allow-Origin"]  = origin
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
    response.headers["Access-Control-Allow-Credentials"] = "true"
    return response


# ── Serve dashboard ───────────────────────────────────────────────────────────

@app.route("/")
def index():
    return send_from_directory("templates", "index.html")


# ── Bot control ───────────────────────────────────────────────────────────────

@app.route("/api/bot/start", methods=["POST"])
def bot_start():
    ok = _bot.start()
    msg = "" if ok else "No session captured yet. Open eldorado.gg with the extension active, then try again."
    return jsonify({"ok": ok, "running": _bot.is_running, "error": msg})

@app.route("/api/bot/stop", methods=["POST"])
def bot_stop():
    _bot.stop()
    return jsonify({"ok": True, "running": _bot.is_running})

@app.route("/api/bot/status")
def bot_status():
    stats = _bot.stats.snapshot()
    return jsonify({
        "running":  _bot.is_running,
        "session":  stats["session"],
        "all_time": stats["all_time"],
    })


# ── Activity feed ─────────────────────────────────────────────────────────────

@app.route("/api/activity")
def activity():
    limit = int(request.args.get("limit", 50))
    return jsonify(_bot.get_activity(limit))


# ── Stats ─────────────────────────────────────────────────────────────────────

@app.route("/api/stats")
def stats():
    return jsonify(_bot.stats.snapshot())

@app.route("/api/stats/reset", methods=["POST"])
def stats_reset():
    _bot.stats.reset_session()
    return jsonify({"ok": True})


# ── Config ────────────────────────────────────────────────────────────────────

@app.route("/api/config")
def get_config():
    cfg = load_config()
    safe = {k: v for k, v in cfg.items() if k not in ("cookies", "_ext_cookies", "_ext_headers")}
    safe["cookies_set"] = bool(cfg.get("cookies"))
    return jsonify(safe)

@app.route("/api/config", methods=["POST"])
def set_config():
    body = request.get_json(force=True)
    if not body:
        return jsonify({"ok": False, "error": "No JSON body"}), 400
    cfg = load_config()
    allowed = [
        "poll_interval_seconds", "min_order_price",
        "platforms", "queue_types", "min_rank", "max_rank",
        "base_price_per_division", "queue_multipliers",
        "platform_multipliers", "custom_rules", "dashboard_port",
    ]
    for key in allowed:
        if key in body:
            cfg[key] = body[key]
    save_config(cfg)
    _bot.reload_config()
    return jsonify({"ok": True})

@app.route("/api/config/cookies", methods=["POST"])
def set_cookies():
    body = request.get_json(force=True)
    cookies = body.get("cookies", {})
    if not isinstance(cookies, dict):
        return jsonify({"ok": False, "error": "cookies must be a dict"}), 400
    cfg = load_config()
    cfg["cookies"] = cookies
    save_config(cfg)
    return jsonify({"ok": True})


# ── Pricing ───────────────────────────────────────────────────────────────────

@app.route("/api/pricing/calculate")
def pricing_calculate():
    rank_from = request.args.get("from", "")
    rank_to   = request.args.get("to",   "")
    queue     = request.args.get("queue",    "Ranked Doubles 2v2")
    platform  = request.args.get("platform", "PC")
    cfg    = load_config()
    engine = PriceEngine(cfg)
    result = engine.live_calculate(rank_from, rank_to, queue, platform)
    return jsonify(result)

@app.route("/api/pricing/ranks")
def get_ranks():
    return jsonify(ALL_RANKS)


# ── Extension bridge — stessa API del bot funzionante ────────────────────────

def _cookie_string_to_dict(cookie_str: str) -> dict:
    """Converte 'name=val; name2=val2' in {'name': 'val', 'name2': 'val2'}"""
    result = {}
    for pair in cookie_str.split(";"):
        pair = pair.strip()
        if "=" in pair:
            k, _, v = pair.partition("=")
            result[k.strip()] = v.strip()
    return result


@app.route("/api/cookie", methods=["POST"])
def receive_cookie():
    """Endpoint principale — riceve cookieString dall'estensione (stesso formato del bot originale)."""
    body        = request.get_json(force=True) or {}
    cookie_str  = body.get("cookieString", "")

    if not cookie_str:
        return jsonify({"ok": False, "error": "cookieString mancante"}), 400

    cookies = _cookie_string_to_dict(cookie_str)

    cfg = load_config()
    cfg["cookie_string"] = cookie_str      # salva anche la stringa raw
    cfg["cookies"]       = cookies
    cfg["_ext_captured_at"] = __import__("datetime").datetime.utcnow().isoformat()
    save_config(cfg)

    # Aggiorna sessione live se il bot sta girando
    if _bot.is_running and hasattr(_bot, "session") and _bot.session:
        for name, value in cookies.items():
            _bot.session.session.cookies.set(name, value, domain="eldorado.gg")

    logger.info(f"[EXTENSION] Cookie ricevuti: {len(cookies)} valori")
    return jsonify({"ok": True, "received": len(cookies)})


@app.route("/api/talkjs-session", methods=["POST"])
def receive_talkjs():
    """Riceve sessionId TalkJS dall'estensione per la chat con i clienti."""
    body       = request.get_json(force=True) or {}
    session_id = body.get("sessionId", "")
    nym_id     = body.get("nymId", "")

    if not session_id:
        return jsonify({"ok": False, "error": "sessionId mancante"}), 400

    cfg = load_config()
    cfg["talkjs_session_id"] = session_id
    cfg["talkjs_nym_id"]     = nym_id
    save_config(cfg)

    if _bot.is_running:
        _bot.config["talkjs_session_id"] = session_id
        _bot.config["talkjs_nym_id"]     = nym_id

    logger.info(f"[EXTENSION] TalkJS session ricevuta: {session_id[:16]}...")
    return jsonify({"ok": True})


# Mantieni anche i vecchi endpoint per compatibilità
@app.route("/api/extension/auth", methods=["POST"])
def extension_auth():
    body = request.get_json(force=True) or {}
    # Supporta sia il vecchio formato {cookies: {}} che il nuovo {cookieString: ""}
    cookie_str = body.get("cookieString", "")
    cookies    = body.get("cookies", {})
    if cookie_str and not cookies:
        cookies = _cookie_string_to_dict(cookie_str)
    cfg = load_config()
    cfg["cookies"] = cookies
    cfg["cookie_string"] = cookie_str or "; ".join(f"{k}={v}" for k, v in cookies.items())
    save_config(cfg)
    return jsonify({"ok": True, "cookies_received": len(cookies)})


@app.route("/api/extension/status")
def extension_status():
    cfg = load_config()
    return jsonify({
        "has_auth":    bool(cfg.get("cookies") or cfg.get("cookie_string")),
        "captured_at": cfg.get("_ext_captured_at", ""),
    })


# ── Ping ─────────────────────────────────────────────────────────────────────

@app.route("/api/extension/orders", methods=["POST"])
def extension_orders():
    """Riceve ordini dall'estensione Chrome e li mette in coda nel bot."""
    body   = request.get_json(force=True) or {}
    orders = body.get("orders", [])
    if not orders:
        return jsonify({"ok": True, "queued": 0})
    for order in orders:
        _bot._order_queue.put(order)
    logger.info(f"[EXTENSION] {len(orders)} ordini in coda")
    return jsonify({"ok": True, "queued": len(orders)})


@app.route("/api/ping")
def ping():
    return jsonify({"ok": True, "status": "rlbot running"})


# ── Run ───────────────────────────────────────────────────────────────────────

def run_server(port: int = 3000, debug: bool = False):
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    logger.info(f"Dashboard → http://localhost:{port}")
    app.run(host="0.0.0.0", port=port, debug=debug, use_reloader=False)


if __name__ == "__main__":
    run_server()
