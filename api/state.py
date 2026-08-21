"""Request-driven Vercel API with browser-assisted continuity.

Vercel Functions are ephemeral. The browser sends its last verified per-game
rosters and countdown continuity so a cold function can resume, refresh due
counts/discovery, and return a complete state without a permanent daemon.
"""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
os.environ.setdefault("PUBLIC_MODE", "1")

import monitor_core as monitor  # noqa: E402

MAX_BODY_BYTES = 512_000
VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,20}$")
VALID_MODES = {"starting", "operational", "incident", "recovery_grace"}
request_lock = threading.Lock()


def safe_int(value, default=0, minimum=0, maximum=10_000_000_000):
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = default
    return max(minimum, min(number, maximum))


def safe_text(value, limit):
    return str(value or "")[:limit]


def safe_streams(value):
    if not isinstance(value, list):
        return []
    clean, seen = [], set()
    for raw in value[:10]:
        if not isinstance(raw, dict):
            continue
        video_id = safe_text(raw.get("videoId"), 20)
        if not VIDEO_ID_RE.fullmatch(video_id) or video_id in seen:
            continue
        seen.add(video_id)
        clean.append({
            "videoId": video_id,
            "channelId": safe_text(raw.get("channelId"), 160) or video_id,
            "name": safe_text(raw.get("name"), 160) or "Live creator",
            "title": safe_text(raw.get("title"), 300) or "Live stream",
            "viewers": safe_int(raw.get("viewers")),
            "viewersLabel": safe_text(raw.get("viewersLabel"), 80) or "Live now",
            "source": "piped" if raw.get("source") == "piped" else "youtube",
            "rank": len(clean) + 1,
        })
    return clean


def bounded_datetime(value):
    parsed = monitor.parse_iso(value)
    if not parsed:
        return None
    now = datetime.now(timezone.utc)
    if parsed < now - timedelta(days=7) or parsed > now + timedelta(days=7):
        return None
    return parsed


def delay_until(value, maximum=90.0):
    parsed = monitor.parse_iso(value)
    if not parsed:
        return 0.0
    return max(0.0, min(maximum, (parsed - datetime.now(timezone.utc)).total_seconds()))


def seed_countdown(game_id, prior):
    continuity = prior.get("continuity") if isinstance(prior, dict) else None
    if not isinstance(continuity, dict):
        continuity = prior.get("countdown") if isinstance(prior, dict) else None
    if not isinstance(continuity, dict) or continuity.get("mode") not in VALID_MODES:
        return
    with monitor.state_lock:
        state = monitor.countdown_states[game_id]
        state.update(
            mode=continuity["mode"],
            target=bounded_datetime(continuity.get("target")),
            cleanup_at=bounded_datetime(continuity.get("cleanupAt") or continuity.get("cleanupTarget")),
            cleanup_seconds=safe_int(continuity.get("cleanupSeconds"), maximum=900) or None,
            cycle=safe_int(continuity.get("cycle"), maximum=10000),
            reason=safe_text(continuity.get("reason"), 500) or state["reason"],
            videos_active=bool(continuity.get("videosActive")),
            maintenance_searching=bool(continuity.get("maintenanceSearching")),
            operational_streak=safe_int(continuity.get("operationalStreak"), maximum=10),
            problem_streak=safe_int(continuity.get("problemStreak"), maximum=10),
            incident_started_at=bounded_datetime(continuity.get("incidentStartedAt")),
            last_processed_check=safe_text(continuity.get("lastProcessedCheck"), 80) or None,
        )


def seed_cache(game_id, kind, prior, discovery_due):
    prefix = "gameplay" if kind == "gameplay" else "maintenance"
    streams = safe_streams(prior.get(prefix + "Streams"))
    checked_at = safe_text(prior.get(prefix + "StreamsCheckedAt"), 80) or None
    next_at = safe_text(prior.get(prefix + "NextCountAt"), 80) or None
    count_delay = delay_until(next_at)
    now_mono = time.monotonic()
    with monitor.state_lock:
        cache = monitor.stream_caches[game_id][kind]
        cache["data"] = streams
        cache["checked_at"] = checked_at
        cache["next_count_at"] = next_at
        cache["next_count_mono"] = now_mono + count_delay if count_delay > 0 else 0.0
        cache["roster_at"] = 0.0 if discovery_due else now_mono


def continuity_snapshot(game_id):
    with monitor.state_lock:
        state = monitor.countdown_states[game_id]
        return {
            "mode": state["mode"],
            "target": monitor.utc_iso(state.get("target")),
            "cleanupAt": monitor.utc_iso(state.get("cleanup_at")),
            "cleanupSeconds": state.get("cleanup_seconds"),
            "cycle": state["cycle"],
            "reason": state["reason"],
            "videosActive": bool(state["videos_active"]),
            "maintenanceSearching": bool(state["maintenance_searching"]),
            "operationalStreak": state.get("operational_streak", 0),
            "problemStreak": state.get("problem_streak", 0),
            "incidentStartedAt": monitor.utc_iso(state.get("incident_started_at")),
            "lastProcessedCheck": state.get("last_processed_check"),
        }


def build_state(body):
    body = body if isinstance(body, dict) else {}
    prior_games = {
        item.get("id"): item for item in body.get("games", [])
        if isinstance(item, dict) and item.get("id") in monitor.GAME_CONFIGS
    }
    now = datetime.now(timezone.utc)
    gameplay_discovery_due = {}
    maintenance_discovery_due = {}

    for game_id in monitor.GAME_IDS:
        prior = prior_games.get(game_id)
        if not prior:
            gameplay_discovery_due[game_id] = True
            maintenance_discovery_due[game_id] = True
            continue
        gameplay_next = monitor.parse_iso(prior.get("gameplayNextDiscoveryAt") or prior.get("rosterNextDiscoveryAt"))
        maintenance_next = monitor.parse_iso(prior.get("maintenanceNextDiscoveryAt") or prior.get("rosterNextDiscoveryAt"))
        gameplay_due = not gameplay_next or gameplay_next <= now
        maintenance_due = not maintenance_next or maintenance_next <= now
        gameplay_discovery_due[game_id] = gameplay_due
        maintenance_discovery_due[game_id] = maintenance_due
        seed_countdown(game_id, prior)
        seed_cache(game_id, "gameplay", prior, gameplay_due)
        seed_cache(game_id, "maintenance", prior, maintenance_due)

    monitor.refresh_status_once()

    # Refresh due work synchronously because no daemon survives a Vercel request.
    for game_id in monitor.GAME_IDS:
        monitor.refresh_stream_cache(game_id, "gameplay")
        with monitor.state_lock:
            searching = monitor.countdown_states[game_id]["maintenance_searching"]
        if searching:
            monitor.refresh_stream_cache(game_id, "maintenance")

    data = monitor.api_state()
    data["serverlessMode"] = True
    for game in data["games"]:
        game_id = game["id"]
        prior = prior_games.get(game_id, {})

        prior_gameplay_next = monitor.parse_iso(prior.get("gameplayNextDiscoveryAt") or prior.get("rosterNextDiscoveryAt"))
        gameplay_interval = (monitor.DISCOVERY_INTERVAL if game.get("gameplayStreams") else
                             monitor.EMPTY_DISCOVERY_RETRY_SECONDS)
        if gameplay_discovery_due.get(game_id, True) or not prior_gameplay_next or prior_gameplay_next <= now:
            gameplay_next = now + timedelta(seconds=gameplay_interval)
        else:
            gameplay_next = min(prior_gameplay_next, now + timedelta(seconds=gameplay_interval))

        prior_maintenance_next = monitor.parse_iso(prior.get("maintenanceNextDiscoveryAt") or prior.get("rosterNextDiscoveryAt"))
        maintenance_searching = bool((game.get("countdown") or {}).get("maintenanceSearching"))
        maintenance_interval = (monitor.DISCOVERY_INTERVAL if game.get("maintenanceStreams") else
                                monitor.EMPTY_DISCOVERY_RETRY_SECONDS)
        if not maintenance_searching:
            maintenance_next = now + timedelta(seconds=monitor.DISCOVERY_INTERVAL)
        elif maintenance_discovery_due.get(game_id, True) or not prior_maintenance_next or prior_maintenance_next <= now:
            maintenance_next = now + timedelta(seconds=maintenance_interval)
        else:
            maintenance_next = min(prior_maintenance_next, now + timedelta(seconds=maintenance_interval))

        game["gameplayNextDiscoveryAt"] = monitor.utc_iso(gameplay_next)
        game["maintenanceNextDiscoveryAt"] = monitor.utc_iso(maintenance_next)
        game["rosterNextDiscoveryAt"] = game["gameplayNextDiscoveryAt"]
        game["continuity"] = continuity_snapshot(game_id)
    return data


class handler(BaseHTTPRequestHandler):
    def send_json(self, payload, status=200):
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Epic-Monitor-Version", monitor.APP_VERSION)
        self.end_headers()
        try:
            self.wfile.write(encoded)
        except (BrokenPipeError, ConnectionResetError):
            return

    def read_body(self):
        try:
            length = min(int(self.headers.get("Content-Length", "0")), MAX_BODY_BYTES)
        except ValueError:
            length = 0
        if length <= 0:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            return {}

    def respond(self, body):
        try:
            with request_lock:
                self.send_json(build_state(body))
        except Exception as exc:
            self.send_json({"error": str(exc), "appVersion": monitor.APP_VERSION}, 500)

    def do_GET(self):
        self.respond({})

    def do_POST(self):
        self.respond(self.read_body())
