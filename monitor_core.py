#!/usr/bin/env python3
"""Epic Games all-in-one local status and YouTube live-stream monitor.

Uses only the Python standard library. One status worker watches every official
Epic Public Status category. A serialized stream scheduler maintains separate
Top 10 gameplay and incident rosters for each supported game without allowing
70 simultaneous upstream checks to overwhelm YouTube or the PC.
"""
from __future__ import annotations

import argparse
import hashlib
import html as html_lib
import json
import mimetypes
import os
import random
import re
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ASSETS_DIR = (ROOT / "assets").resolve()
THEMES_FILE = ASSETS_DIR / "themes.json"
APP_VERSION = "2026.08.21-epic-all-v1"
SERVER_PORT = 8879
NOTIFY_ENABLED = False
PUBLIC_MODE = os.environ.get("PUBLIC_MODE", "0").lower() in {"1", "true", "yes"}

EPIC_SUMMARY = "https://status.epicgames.com/api/v2/summary.json"
EPIC_MAINTENANCE = "https://status.epicgames.com/api/v2/scheduled-maintenances/active.json"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
}

STATUS_INTERVAL = 10
COUNT_MIN_SECONDS = 20.0
COUNT_MAX_SECONDS = 30.0
DISCOVERY_INTERVAL = 600
EMPTY_DISCOVERY_RETRY_SECONDS = 10

MAINTENANCE_TERMS = (
    "countdown", "downtime", "maintenance", "servers down", "server down",
    "servers offline", "server offline", "not responding", "waiting room",
    "server status", "servers back", "server return", "update waiting",
    "new season countdown", "compte à rebours", "serveurs", "mantenimiento",
    "servidores", "cuenta regresiva", "manutenção", "contagem regressiva",
    "wartung", "odliczanie", "serwery", "outage",
)
BAD_PHRASES = (
    "24/7", "free vbucks", "free v-bucks", "free skin", "free credits", "credit giveaway",
    "credits giveaway", "item giveaway", "free items", "free codes", "xp glitch",
    "afk xp", "account giveaway", "gift card codes", "(rerun)", "trading live",
    "trade live", "trading sprites", "giveaway",
)

GAME_CONFIGS = {
    "fortnite": {
        "name": "Fortnite",
        "status_group": "Fortnite",
        "aliases": ("fortnite",),
        "exclude_identity": ("lego fortnite", "fortnite festival", "rocket racing"),
        "queries": (
            "fortnite gameplay live", "fortnite ranked live", "fortnite battle royale live",
            "fortnite zero build live", "fortnite reload live", "fortnite tournament live",
        ),
        "gameplay_terms": ("live", "gameplay", "ranked", "battle royale", "zero build", "reload", "tournament", "creative", "solo", "duo", "squad"),
        "theme_title": "Fortnite Override | Chapter 7 Season 4",
        "theme_file": "theme-fortnite.jpg",
        "theme_source": "https://www.fortnite.com/news/fortnite-override-break-the-rules-change-the-game",
        "theme_feed": "https://r.jina.ai/https://www.fortnite.com/news",
    },
    "lego-fortnite": {
        "name": "LEGO Fortnite",
        "status_group": "LEGO Fortnite",
        "aliases": ("lego fortnite", "fortnite lego", "lego odyssey", "lego brick life"),
        "exclude_identity": (),
        "queries": (
            "LEGO Fortnite gameplay live", "LEGO Fortnite Odyssey live",
            "LEGO Fortnite Brick Life live", "LEGO Fortnite Expeditions live",
        ),
        "gameplay_terms": ("live", "gameplay", "odyssey", "brick life", "expeditions", "survival", "building"),
        "theme_title": "LEGO Fortnite Odyssey",
        "theme_file": "theme-lego-fortnite.jpg",
        "theme_source": "https://www.fortnite.com/categories/lego",
        "theme_feed": "https://r.jina.ai/https://www.fortnite.com/categories/lego",
    },
    "fortnite-festival": {
        "name": "Fortnite Festival",
        "status_group": "Fortnite Festival",
        "aliases": ("fortnite festival",),
        "exclude_identity": (),
        "queries": (
            "Fortnite Festival gameplay live", "Fortnite Festival main stage live",
            "Fortnite Festival battle stage live", "Fortnite Festival expert live",
        ),
        "gameplay_terms": ("live", "gameplay", "main stage", "battle stage", "festival", "jam track", "expert", "drums", "vocals", "guitar"),
        "theme_title": "Fortnite Festival Season 15 | Lil Tecca",
        "theme_file": "theme-fortnite-festival.jpg",
        "theme_source": "https://www.fortnite.com/news/lil-tecca-takes-the-stage-as-fortnite-festivals-season-15-icon",
        "theme_feed": "https://r.jina.ai/https://www.fortnite.com/news/tag/fortnite-festival",
    },
    "rocket-racing": {
        "name": "Rocket Racing",
        "status_group": "Rocket Racing",
        "aliases": ("rocket racing",),
        "exclude_identity": ("rocket league", "sideswipe"),
        "queries": (
            "Rocket Racing gameplay live", "Rocket Racing ranked live",
            "Fortnite Rocket Racing live", "Rocket Racing speed run live",
        ),
        "gameplay_terms": ("live", "gameplay", "ranked", "racing", "speed run", "race", "drift"),
        "theme_title": "Rocket Racing | Official Key Art",
        "theme_file": "theme-rocket-racing.jpg",
        "theme_source": "https://www.fortnite.com/news/rocket-racing-v28-20-swerves-in-with-advanced-tracks",
        "theme_feed": "https://r.jina.ai/https://www.fortnite.com/news/rocket-racing-v28-20-swerves-in-with-advanced-tracks", 
    },
    "rocket-league": {
        "name": "Rocket League",
        "status_group": "Rocket League",
        "aliases": ("rocket league", "rocketleague", "rlcs"),
        "strong_identity": ("grand champion", "supersonic legend", "road to ssl", "gc1", "gc2", "gc3"),
        "exclude_identity": ("sideswipe", "rocket racing"),
        "queries": (
            "Rocket League gameplay live", "Rocket League ranked 2v2 live",
            "Rocket League ranked 3v3 live", "Rocket League 1v1 live",
            "Rocket League tournament live", "Rocket League freestyle live", "Rocket League RLCS live",
        ),
        "gameplay_terms": ("live", "gameplay", "ranked", "competitive", "1v1", "2v2", "3v3", "tournament", "rlcs", "freestyle", "grand champion", "ssl", "hoops", "rumble", "dropshot", "snow day"),
        "theme_title": "Rocket League Season 23 | FIFA World Cup 2026",
        "theme_file": "theme-rocket-league.webp",
        "theme_source": "https://www.rocketleague.com/news/hit-the-pitch-for-the-world-cup-in-rocket-league-season-23",
        "theme_feed": "https://r.jina.ai/https://www.rocketleague.com/news",
    },
    "rocket-league-sideswipe": {
        "name": "Rocket League Sideswipe",
        "status_group": "Rocket League Sideswipe",
        "aliases": ("rocket league sideswipe", "sideswipe"),
        "exclude_identity": (),
        "queries": (
            "Rocket League Sideswipe gameplay live", "Sideswipe ranked live",
            "Rocket League Sideswipe 1v1 live", "Rocket League Sideswipe 2v2 live",
        ),
        "gameplay_terms": ("live", "gameplay", "ranked", "1v1", "2v2", "hoops", "sideswipe"),
        "theme_title": "Rocket League Sideswipe Season 24",
        "theme_file": "theme-rocket-league-sideswipe.webp",
        "theme_source": "https://sideswipe.rocketleague.com/news/squash-and-tinker-in-rocket-league-sideswipe-season-24",
        "theme_feed": "https://r.jina.ai/https://sideswipe.rocketleague.com/news/squash-and-tinker-in-rocket-league-sideswipe-season-24",
    },
    "fall-guys": {
        "name": "Fall Guys",
        "status_group": "Fall Guys",
        "aliases": ("fall guys", "fallguys"),
        "exclude_identity": (),
        "queries": (
            "Fall Guys gameplay live", "Fall Guys ranked knockout live",
            "Fall Guys customs live", "Fall Guys tournament live",
        ),
        "gameplay_terms": ("live", "gameplay", "ranked", "knockout", "customs", "tournament", "solo", "squads", "duos"),
        "theme_title": "Fall Guys | Crown Jam",
        "theme_file": "theme-fall-guys.jpg",
        "theme_source": "https://www.fallguys.com/news/the-beans-slam-dunk-in-fortnite-for-a-limited-time-crown-jam",
        "theme_feed": "https://r.jina.ai/https://www.fallguys.com/news/the-beans-slam-dunk-in-fortnite-for-a-limited-time-crown-jam",
    },
}
GAME_IDS = tuple(GAME_CONFIGS)

ACCESSORY_GROUPS = {
    "store-platform": {
        "title": "Store & Platform",
        "groups": ("Epic Games Store", "Epic Online Services"),
    },
    "creation-publishing": {
        "title": "Creation & Publishing",
        "groups": ("Support-A-Creator", "Unreal Engine", "UEFN"),
    },
    "web-cloud": {
        "title": "Web & Cloud",
        "groups": ("Epic Games Website", "Twinmotion Cloud"),
    },
}

state_lock = threading.RLock()
status_refresh_lock = threading.Lock()
stream_refresh_lock = threading.Lock()
theme_refresh_lock = threading.Lock()
stream_wakeup = threading.Event()

platform_state = {
    "reachable": False,
    "ready": False,
    "overall": "Starting",
    "checkedAt": None,
    "error": None,
}
game_statuses = {game_id: None for game_id in GAME_IDS}
accessory_statuses = {group_id: None for group_id in ACCESSORY_GROUPS}
countdown_states = {
    game_id: {
        "mode": "starting",
        "target": None,
        "cleanup_at": None,
        "cleanup_seconds": None,
        "cycle": 0,
        "reason": "Waiting for official status",
        "videos_active": False,
        "maintenance_searching": False,
        "operational_streak": 0,
        "problem_streak": 0,
        "incident_started_at": None,
        "last_processed_check": None,
    }
    for game_id in GAME_IDS
}

def new_stream_cache():
    return {
        "roster_at": 0.0,
        "checked_at": None,
        "next_count_mono": 0.0,
        "next_count_at": None,
        "data": [],
    }

stream_caches = {
    game_id: {"gameplay": new_stream_cache(), "maintenance": new_stream_cache()}
    for game_id in GAME_IDS
}

try:
    loaded_themes = json.loads(THEMES_FILE.read_text(encoding="utf-8"))
except Exception:
    loaded_themes = {}
theme_states = {}
for game_id, config in GAME_CONFIGS.items():
    metadata = loaded_themes.get(game_id) if isinstance(loaded_themes, dict) else None
    expected = ASSETS_DIR / config["theme_file"]
    if not metadata or not expected.exists():
        metadata = {
            "title": config["theme_title"],
            "imagePath": "/assets/" + config["theme_file"],
            "sourcePage": config["theme_source"],
            "sourceUrl": config["theme_source"],
            "assetVersion": hashlib.sha256(expected.read_bytes()).hexdigest()[:12] if expected.exists() else game_id,
            "provider": "official source",
            "automatic": True,
        }
    theme_states[game_id] = metadata


def fetch_json(url: str, timeout: int = 20):
    request = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def fetch_text(url: str, timeout: int = 25):
    request = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read().decode("utf-8", "ignore")


def parse_iso(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except Exception:
        return None


def utc_iso(value):
    if not value:
        return None
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def flatten_component_ids(value):
    found = set()
    if isinstance(value, dict):
        if value.get("id"):
            found.add(str(value["id"]))
        for child in value.values():
            found.update(flatten_component_ids(child))
    elif isinstance(value, list):
        for child in value:
            found.update(flatten_component_ids(child))
    elif isinstance(value, str):
        found.add(value)
    return found


def group_snapshot(summary, group_name):
    components = summary.get("components", [])
    group = next((item for item in components if item.get("group") is True and item.get("name") == group_name), None)
    if not group:
        return {
            "name": group_name,
            "status": "unknown",
            "ready": False,
            "componentIds": [],
            "details": [],
        }
    group_id = group.get("id")
    children = [item for item in components if item.get("group_id") == group_id]
    details = [{"name": item.get("name", "Service"), "status": item.get("status", "unknown")} for item in children]
    statuses = [group.get("status", "unknown")] + [item["status"] for item in details]
    return {
        "name": group_name,
        "status": group.get("status", "unknown"),
        "ready": bool(statuses) and all(status == "operational" for status in statuses),
        "componentIds": [group_id] + [item.get("id") for item in children if item.get("id")],
        "details": details,
    }


def maintenance_snapshot_for_game(game_id, active, game_snapshot):
    config = GAME_CONFIGS[game_id]
    watched_ids = set(game_snapshot.get("componentIds", []))
    for item in active.get("scheduled_maintenances", []):
        updates = item.get("incident_updates", [])
        latest = updates[0] if updates else {}
        blob = (item.get("name", "") + " " + latest.get("body", "")).lower()
        component_ids = flatten_component_ids(item.get("components", []))
        direct = bool(watched_ids & component_ids)
        named = any(alias in blob for alias in config.get("aliases", ()))
        # A generic Fortnite maintenance normally affects all four Fortnite-family modes.
        family = game_id in {"fortnite", "lego-fortnite", "fortnite-festival", "rocket-racing"} and "fortnite" in blob
        if not (direct or named or family):
            continue
        return {
            "name": item.get("name", f"{config['name']} maintenance"),
            "status": item.get("status", "unknown"),
            "scheduledUntil": item.get("scheduled_until"),
            "updatedAt": item.get("updated_at"),
            "message": latest.get("body", "Official maintenance remains active."),
        }
    return None


def build_status_bundle(summary, active):
    games = {}
    all_ready = []
    for game_id, config in GAME_CONFIGS.items():
        snapshot = group_snapshot(summary, config["status_group"])
        snapshot["maintenance"] = maintenance_snapshot_for_game(game_id, active, snapshot)
        games[game_id] = snapshot
        all_ready.append(snapshot["ready"])

    accessories = {}
    for category_id, category in ACCESSORY_GROUPS.items():
        groups = [group_snapshot(summary, name) for name in category["groups"]]
        accessories[category_id] = {
            "title": category["title"],
            "ready": all(group["ready"] for group in groups),
            "groups": groups,
        }
        all_ready.extend(group["ready"] for group in groups)

    return games, accessories, bool(all_ready) and all(all_ready)


def set_next_estimate_locked(game_id, status, now):
    state = countdown_states[game_id]
    maintenance = status.get("maintenance") or {}
    official_until = parse_iso(maintenance.get("scheduledUntil"))
    maintenance_status = maintenance.get("status", "")
    state["cycle"] += 1
    if official_until and official_until > now + timedelta(seconds=5):
        target = official_until
        reason = "Using Epic’s official scheduled maintenance end"
    elif maintenance_status == "verifying":
        target = now + timedelta(minutes=5)
        reason = "Epic is verifying services; next readiness check in 5 minutes"
    elif maintenance_status in {"in_progress", "scheduled"}:
        target = now + timedelta(minutes=10)
        reason = "Maintenance remains active; next readiness check in 10 minutes"
    else:
        target = now + timedelta(minutes=5)
        reason = "Some services are not operational; next readiness check in 5 minutes"
    state.update(target=target, reason=reason)


def reset_maintenance_cache_locked(game_id):
    stream_caches[game_id]["maintenance"] = new_stream_cache()


def countdown_snapshot_locked(game_id, ready):
    state = countdown_states[game_id]
    return {
        "ready": ready,
        "mode": state["mode"],
        "target": utc_iso(state.get("target")),
        "cleanupTarget": utc_iso(state.get("cleanup_at")),
        "cleanupSeconds": state.get("cleanup_seconds"),
        "cycle": state["cycle"],
        "reason": state["reason"],
        "videosActive": bool(state["videos_active"]),
        "maintenanceSearching": bool(state["maintenance_searching"]),
        "incidentStartedAt": utc_iso(state.get("incident_started_at")),
    }


def update_countdown_locked(game_id, status, check_id):
    state = countdown_states[game_id]
    ready = bool(status.get("ready"))
    maintenance = status.get("maintenance")
    now = datetime.now(timezone.utc)
    event = None
    if check_id and state.get("last_processed_check") == check_id:
        return countdown_snapshot_locked(game_id, ready), None
    state["last_processed_check"] = check_id

    if state["mode"] == "starting":
        if ready:
            state.update(mode="operational", target=None, cleanup_at=None, cleanup_seconds=None,
                         reason="All watched services are operational", videos_active=False,
                         maintenance_searching=False, operational_streak=0, problem_streak=0)
            reset_maintenance_cache_locked(game_id)
        else:
            state.update(mode="incident", target=None, cleanup_at=None, cleanup_seconds=None,
                         videos_active=True, maintenance_searching=True, operational_streak=0,
                         problem_streak=0, incident_started_at=now)
            set_next_estimate_locked(game_id, status, now)
            reset_maintenance_cache_locked(game_id)
            event = "incident_started"

    elif state["mode"] == "operational":
        if ready:
            state["problem_streak"] = 0
        else:
            state["problem_streak"] += 1
            if maintenance or state["problem_streak"] >= 2:
                state.update(mode="incident", target=None, cleanup_at=None, cleanup_seconds=None,
                             videos_active=True, maintenance_searching=True, operational_streak=0,
                             problem_streak=0, incident_started_at=now)
                set_next_estimate_locked(game_id, status, now)
                reset_maintenance_cache_locked(game_id)
                event = "incident_started"
            else:
                state["reason"] = "Possible issue detected; confirming on the next official check"

    elif state["mode"] == "incident":
        if ready:
            state["operational_streak"] += 1
            if state["operational_streak"] >= 2:
                delay = random.SystemRandom().randint(300, 600)
                state.update(mode="recovery_grace", target=None,
                             cleanup_at=now + timedelta(seconds=delay), cleanup_seconds=delay,
                             reason=f"Recovery confirmed; maintenance streams close in {delay // 60}–{(delay + 59) // 60} minutes",
                             operational_streak=0, problem_streak=0, videos_active=True,
                             maintenance_searching=False)
                event = "recovery_confirmed"
        else:
            state["operational_streak"] = 0
            official_until = parse_iso((maintenance or {}).get("scheduledUntil"))
            if official_until and official_until > now + timedelta(seconds=5):
                if state.get("target") != official_until:
                    state.update(target=official_until, reason="Epic revised the official maintenance target")
            elif state.get("target") is None or now >= state["target"]:
                set_next_estimate_locked(game_id, status, now)

    elif state["mode"] == "recovery_grace":
        if not ready:
            state.update(mode="incident", target=None, cleanup_at=None, cleanup_seconds=None,
                         videos_active=True, maintenance_searching=True, operational_streak=0, problem_streak=0)
            set_next_estimate_locked(game_id, status, now)
            event = "recovery_reversed"
        elif state.get("cleanup_at") and now >= state["cleanup_at"]:
            state.update(mode="operational", target=None, cleanup_at=None, cleanup_seconds=None,
                         reason="All watched services are operational", videos_active=False,
                         maintenance_searching=False, operational_streak=0, problem_streak=0)
            reset_maintenance_cache_locked(game_id)
            event = "videos_closed"

    return countdown_snapshot_locked(game_id, ready), event


def notify_windows(title, message):
    if os.name != "nt" or not NOTIFY_ENABLED:
        return
    try:
        safe_title = html_lib.escape(title)
        safe_message = html_lib.escape(message)
        xml = f"<toast><visual><binding template='ToastGeneric'><text>{safe_title}</text><text>{safe_message}</text></binding></visual></toast>"
        script = (
            "$x=New-Object Windows.Data.Xml.Dom.XmlDocument;"
            f"$x.LoadXml('{xml.replace(chr(39), '&apos;')}');"
            "$n=[Windows.UI.Notifications.ToastNotification]::new($x);"
            "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('Epic Games All-in-One Monitor').Show($n)"
        )
        subprocess.Popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", script])
    except Exception:
        pass


def handle_game_event(game_id, event):
    if not event:
        return
    name = GAME_CONFIGS[game_id]["name"]
    if event == "incident_started":
        notify_windows(f"{name} issue detected", "Maintenance broadcasts and a readiness countdown are now active.")
        if NOTIFY_ENABLED:
            try:
                webbrowser.open(f"http://127.0.0.1:{SERVER_PORT}/?game={urllib.parse.quote(game_id)}&event=issue")
            except Exception:
                pass
        stream_wakeup.set()
    elif event == "recovery_confirmed":
        notify_windows(f"{name} recovery confirmed", "Maintenance streams will close automatically after the recovery grace.")
    elif event == "recovery_reversed":
        notify_windows(f"{name} issue returned", "Recovery grace was cancelled and incident monitoring resumed.")
        stream_wakeup.set()


def refresh_status_once():
    if not status_refresh_lock.acquire(blocking=False):
        return
    try:
        now = datetime.now(timezone.utc)
        check_id = utc_iso(now)
        try:
            with ThreadPoolExecutor(max_workers=2) as pool:
                summary_future = pool.submit(fetch_json, EPIC_SUMMARY)
                active_future = pool.submit(fetch_json, EPIC_MAINTENANCE)
                summary = summary_future.result()
                active = active_future.result()
            games, accessories, all_ready = build_status_bundle(summary, active)
            overall = summary.get("status", {}).get("description", "Unknown")
            events = []
            with state_lock:
                game_statuses.update(games)
                accessory_statuses.update(accessories)
                platform_state.update(reachable=True, ready=all_ready, overall=overall,
                                      checkedAt=check_id, error=None)
                for game_id, status in games.items():
                    _, event = update_countdown_locked(game_id, status, check_id)
                    if event:
                        events.append((game_id, event))
            for game_id, event in events:
                handle_game_event(game_id, event)
        except Exception as exc:
            with state_lock:
                platform_state.update(reachable=False, checkedAt=check_id, error=str(exc))
    finally:
        status_refresh_lock.release()


def status_loop():
    while True:
        started = time.monotonic()
        refresh_status_once()
        elapsed = time.monotonic() - started
        time.sleep(max(0.25, STATUS_INTERVAL - elapsed))


def text_value(obj):
    if not isinstance(obj, dict):
        return ""
    if "simpleText" in obj:
        return obj["simpleText"]
    return "".join(run.get("text", "") for run in obj.get("runs", []))


def walk_renderers(obj):
    if isinstance(obj, dict):
        if "videoRenderer" in obj:
            yield obj["videoRenderer"]
        for value in obj.values():
            yield from walk_renderers(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from walk_renderers(value)


def initial_data(page_html):
    for marker in ("var ytInitialData = ", "ytInitialData = "):
        position = page_html.find(marker)
        if position >= 0:
            return json.JSONDecoder().raw_decode(page_html[position + len(marker):])[0]
    raise ValueError("YouTube initial data was not found")


def renderer_is_live(renderer):
    labels = []
    for badge in renderer.get("badges", []):
        metadata = badge.get("metadataBadgeRenderer", {})
        labels.extend((metadata.get("label", ""), metadata.get("style", "")))
    overlay = json.dumps(renderer.get("thumbnailOverlays", []))
    return "LIVE" in (" ".join(labels) + " " + overlay).upper()


def viewer_number(label):
    cleaned = str(label).lower().replace(",", "").replace("\u202f", "").replace(" ", "")
    match = re.search(r"(\d+(?:\.\d+)?)([kmb]?)", cleaned)
    if not match:
        return 0
    number = float(match.group(1))
    number *= {"k": 1_000, "m": 1_000_000, "b": 1_000_000_000}.get(match.group(2), 1)
    return int(number)


def matches_identity(game_id, identity_blob):
    config = GAME_CONFIGS[game_id]
    if any(term in identity_blob for term in config.get("exclude_identity", ())):
        return False
    if any(term in identity_blob for term in config.get("aliases", ())):
        return True
    return any(term in identity_blob for term in config.get("strong_identity", ()))


def scrape_youtube_query(query, game_id, kind):
    config = GAME_CONFIGS[game_id]
    url = "https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(query) + "&sp=EgJAAQ%253D%253D"
    data = initial_data(fetch_text(url))
    found = []
    for renderer in walk_renderers(data):
        if not renderer_is_live(renderer):
            continue
        video_id = renderer.get("videoId", "")
        owner = renderer.get("ownerText") or renderer.get("longBylineText") or {}
        name = text_value(owner).strip()
        title = text_value(renderer.get("title")).strip()
        views_label = text_value(renderer.get("viewCountText")).strip() or "Live now"
        description = " ".join(text_value(item.get("snippetText")) for item in renderer.get("detailedMetadataSnippets", []))
        runs = owner.get("runs", [])
        channel_id = ""
        if runs:
            channel_id = runs[0].get("navigationEndpoint", {}).get("browseEndpoint", {}).get("browseId", "")
        identity_blob = f"{name} {title}".lower()
        blob = f"{identity_blob} {description}".lower()
        if not video_id or not name or not title or not matches_identity(game_id, identity_blob):
            continue
        if any(phrase in blob for phrase in BAD_PHRASES):
            continue
        maintenance_match = any(term in blob for term in MAINTENANCE_TERMS)
        if kind == "maintenance" and not maintenance_match:
            continue
        if kind == "gameplay":
            if maintenance_match or not any(term in blob for term in config["gameplay_terms"]):
                continue
        if name.lower() in {config["name"].lower(), "epic games", "psyonix"}:
            continue
        found.append({
            "videoId": video_id,
            "channelId": channel_id or name.lower(),
            "name": name,
            "title": title,
            "viewers": viewer_number(views_label),
            "viewersLabel": views_label,
            "source": "youtube",
        })
    return found


PIPED_SEARCH_APIS = (
    "https://api.piped.private.coffee",
)


def scrape_piped_query(query, game_id, kind):
    """Fallback live search for cloud IPs that YouTube blocks directly."""
    config = GAME_CONFIGS[game_id]
    last_error = None
    for base in PIPED_SEARCH_APIS:
        try:
            url = base + "/search?" + urllib.parse.urlencode({"q": query, "filter": "all"})
            payload = fetch_json(url, timeout=18)
            found = []
            for item in payload.get("items", [])[:40]:
                if item.get("type") != "stream" or item.get("duration") != -1:
                    continue
                watch_url = str(item.get("url", ""))
                match = re.search(r"[?&]v=([A-Za-z0-9_-]{6,20})", watch_url)
                if not match:
                    continue
                video_id = match.group(1)
                name = str(item.get("uploaderName") or "").strip()
                title = str(item.get("title") or "").strip()
                description = str(item.get("shortDescription") or "")
                identity_blob = f"{name} {title}".lower()
                blob = f"{identity_blob} {description}".lower()
                if not name or not title or not matches_identity(game_id, identity_blob):
                    continue
                if any(phrase in blob for phrase in BAD_PHRASES):
                    continue
                maintenance_match = any(term in blob for term in MAINTENANCE_TERMS)
                if kind == "maintenance" and not maintenance_match:
                    continue
                if kind == "gameplay" and (maintenance_match or not any(term in blob for term in config["gameplay_terms"])):
                    continue
                if name.lower() in {config["name"].lower(), "epic games", "psyonix"}:
                    continue
                uploader_url = str(item.get("uploaderUrl") or "")
                channel_id = uploader_url.rsplit("/", 1)[-1] if "/" in uploader_url else name.lower()
                viewers = max(0, int(item.get("views") or 0))
                found.append({
                    "videoId": video_id,
                    "channelId": channel_id,
                    "name": name,
                    "title": title,
                    "viewers": viewers,
                    "viewersLabel": f"{viewers:,} watching" if viewers else "Live now",
                    "source": "piped",
                })
            return found
        except Exception as exc:
            last_error = exc
    if last_error:
        raise last_error
    return []


def scrape_query(query, game_id, kind):
    try:
        direct = scrape_youtube_query(query, game_id, kind)
        if direct:
            return direct
    except Exception:
        pass
    return scrape_piped_query(query, game_id, kind)


def youtube_player_response(page_html):
    marker = "var ytInitialPlayerResponse = "
    position = page_html.find(marker)
    if position < 0:
        return None
    try:
        return json.JSONDecoder().raw_decode(page_html[position + len(marker):])[0]
    except Exception:
        return None


def refresh_direct_count(stream):
    if stream.get("source") == "piped":
        return dict(stream)
    try:
        page_html = fetch_text("https://www.youtube.com/watch?v=" + urllib.parse.quote(stream["videoId"]), timeout=20)
        player = youtube_player_response(page_html)
        if player is not None and player.get("videoDetails", {}).get("isLiveContent") is False:
            return None
        primary = page_html.find('"videoPrimaryInfoRenderer":{')
        segment = page_html[primary:primary + 8000] if primary >= 0 else ""
        renderer_at = segment.find('"videoViewCountRenderer":{')
        count_segment = segment[renderer_at:renderer_at + 1800] if renderer_at >= 0 else ""
        match = re.search(r'"originalViewCount":"(\d+)"', count_segment)
        updated = dict(stream)
        if "watching now" in count_segment and match:
            updated["viewers"] = int(match.group(1))
            updated["viewersLabel"] = f'{updated["viewers"]:,} watching'
            return updated
        if count_segment and " views" in count_segment and "watching now" not in count_segment:
            return None
        return updated
    except Exception:
        return dict(stream)


def update_direct_counts(streams, game_id=None, kind="gameplay"):
    if not streams:
        return []
    updated = []
    with ThreadPoolExecutor(max_workers=min(6, len(streams))) as pool:
        futures = [pool.submit(refresh_direct_count, stream) for stream in streams]
        for future in futures:
            result = future.result()
            if result is not None:
                updated.append(result)

    # Piped-sourced streams use one lightweight search as a count refresh. Only
    # existing IDs are updated here, so this does not change the discovery roster.
    if game_id and any(stream.get("source") == "piped" for stream in updated):
        config = GAME_CONFIGS[game_id]
        query = (f"{config['name']} maintenance live countdown" if kind == "maintenance"
                 else config["queries"][0])
        try:
            latest = {item["videoId"]: item for item in scrape_piped_query(query, game_id, kind)}
            for index, stream in enumerate(updated):
                match = latest.get(stream["videoId"])
                if match:
                    replacement = dict(stream)
                    replacement["viewers"] = match.get("viewers", stream.get("viewers", 0))
                    replacement["viewersLabel"] = match.get("viewersLabel", stream.get("viewersLabel", "Live now"))
                    updated[index] = replacement
        except Exception:
            pass

    for stream in updated:
        if not stream.get("viewers"):
            stream["viewers"] = viewer_number(stream.get("viewersLabel", ""))
    updated.sort(key=lambda item: (-item.get("viewers", 0), item.get("name", "").lower()))
    for rank, stream in enumerate(updated, 1):
        stream["rank"] = rank
    return updated


def refresh_stream_cache(game_id, kind):
    config = GAME_CONFIGS[game_id]
    now_mono = time.monotonic()
    with state_lock:
        cache = stream_caches[game_id][kind]
        cached = [dict(item) for item in cache["data"]]
        discovery_due = not cache["roster_at"] or now_mono - cache["roster_at"] >= DISCOVERY_INTERVAL
        count_due = not cache["next_count_mono"] or now_mono >= cache["next_count_mono"]
        if not discovery_due and not count_due:
            return
        incident_name = ((game_statuses.get(game_id) or {}).get("maintenance") or {}).get("name", "")

    ranked = cached
    if discovery_due:
        queries = list(config["queries"])
        if kind == "maintenance":
            queries = [
                f"{config['name']} maintenance live countdown",
                f"{config['name']} servers down live",
                f"{config['name']} server status live",
                f"{config['name']} update countdown live",
            ]
            if incident_name:
                queries.insert(0, f"{config['name']} {incident_name} live countdown")
        by_channel = {}
        try:
            with ThreadPoolExecutor(max_workers=min(6, len(queries))) as pool:
                futures = [pool.submit(scrape_query, query, game_id, kind) for query in queries]
                for future in as_completed(futures):
                    for stream in future.result():
                        prior = by_channel.get(stream["channelId"])
                        if prior is None or stream["viewers"] > prior["viewers"]:
                            by_channel[stream["channelId"]] = stream
            searched = sorted(by_channel.values(), key=lambda item: (-item["viewers"], item["name"].lower()))[:10]
            if searched:
                known = {item.get("channelId") or item.get("videoId") for item in searched}
                for old in cached:
                    key = old.get("channelId") or old.get("videoId")
                    if len(searched) >= 10:
                        break
                    if key not in known:
                        searched.append(old)
                        known.add(key)
                ranked = searched[:10]
        except Exception:
            ranked = cached

    if count_due or discovery_due:
        ranked = update_direct_counts(ranked[:10], game_id, kind)
    completed_at = datetime.now(timezone.utc)
    completed_mono = time.monotonic()
    next_delay = random.SystemRandom().uniform(COUNT_MIN_SECONDS, COUNT_MAX_SECONDS)
    with state_lock:
        cache = stream_caches[game_id][kind]
        cache["data"] = ranked
        if discovery_due:
            # A verified roster starts the normal 10-minute discovery window.
            # Empty categories retry after 10 seconds instead of waiting 10 minutes.
            cache["roster_at"] = (completed_mono if ranked else
                                  completed_mono - DISCOVERY_INTERVAL + EMPTY_DISCOVERY_RETRY_SECONDS)
        cache["checked_at"] = utc_iso(completed_at)
        cache["next_count_mono"] = completed_mono + next_delay
        cache["next_count_at"] = utc_iso(completed_at + timedelta(seconds=next_delay))


def stream_scheduler_loop():
    while True:
        did_work = False
        for game_id in GAME_IDS:
            try:
                with state_lock:
                    gameplay = stream_caches[game_id]["gameplay"]
                    now_mono = time.monotonic()
                    gameplay_due = (not gameplay["roster_at"] or now_mono - gameplay["roster_at"] >= DISCOVERY_INTERVAL or
                                    not gameplay["next_count_mono"] or now_mono >= gameplay["next_count_mono"])
                    maintenance_due = False
                    if countdown_states[game_id]["maintenance_searching"]:
                        maintenance = stream_caches[game_id]["maintenance"]
                        maintenance_due = (not maintenance["roster_at"] or now_mono - maintenance["roster_at"] >= DISCOVERY_INTERVAL or
                                           not maintenance["next_count_mono"] or now_mono >= maintenance["next_count_mono"])
                if gameplay_due:
                    with stream_refresh_lock:
                        refresh_stream_cache(game_id, "gameplay")
                    did_work = True
                if maintenance_due:
                    with stream_refresh_lock:
                        refresh_stream_cache(game_id, "maintenance")
                    did_work = True
            except Exception as exc:
                print(f"Stream scheduler error ({game_id}): {exc}", flush=True)
        if did_work:
            time.sleep(0.2)
            continue
        stream_wakeup.wait(timeout=1.0)
        stream_wakeup.clear()


def official_art_url(url):
    try:
        host = (urllib.parse.urlparse(url).hostname or "").lower()
        return (host == "cms-assets.unrealengine.com" or host == "cdn2.unrealengine.com" or
                host.endswith(".epicgames.com") or host.endswith(".graphassets.com"))
    except Exception:
        return False


def image_extension(data, content_type=""):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return ".webp"
    if "png" in content_type:
        return ".png"
    if "jpeg" in content_type or "jpg" in content_type:
        return ".jpg"
    if "webp" in content_type:
        return ".webp"
    return None


def discover_theme_from_feed(game_id):
    config = GAME_CONFIGS[game_id]
    markdown = fetch_text(config["theme_feed"], timeout=60)
    matches = re.finditer(r"!\[([^\]]*)\]\((https://[^)\s]+)\)", markdown)
    for match in matches:
        alt = html_lib.unescape(match.group(1)).strip()
        url = html_lib.unescape(match.group(2)).replace("\\u0026", "&")
        lower = url.lower()
        if not official_art_url(url) or "blur=amount" in lower or "width:30" in lower:
            continue
        context = markdown[max(0, match.start() - 450):match.start() + 850]
        identity_context = (alt + " " + context).lower()
        if game_id not in {"fortnite", "rocket-league-sideswipe"} and not any(alias in identity_context for alias in config.get("aliases", ())):
            continue
        title_match = re.search(r"(?:#|\*\*)+\s*([^\n\]]{5,160})", context)
        title = alt or (title_match.group(1).strip("*# []") if title_match else config["theme_title"])
        if title.lower().startswith("image ") or len(title) > 150:
            title = config["theme_title"]
        return url, title
    return None, None


def download_theme(game_id, url, title):
    request = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(request, timeout=45) as response:
        content_type = response.headers.get("Content-Type", "").lower()
        data = response.read(15 * 1024 * 1024 + 1)
    if len(data) > 15 * 1024 * 1024:
        raise ValueError("Artwork exceeds 15 MB")
    extension = image_extension(data, content_type)
    if not extension:
        raise ValueError("Unsupported artwork format")
    destination = ASSETS_DIR / f"theme-{game_id}{extension}"
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    temporary.write_bytes(data)
    os.replace(temporary, destination)
    for old in ASSETS_DIR.glob(f"theme-{game_id}.*"):
        if old != destination and not old.name.endswith(".tmp"):
            try:
                old.unlink()
            except OSError:
                pass
    metadata = {
        "title": title or GAME_CONFIGS[game_id]["theme_title"],
        "imagePath": "/assets/" + destination.name,
        "sourcePage": GAME_CONFIGS[game_id]["theme_source"],
        "sourceUrl": url,
        "assetVersion": hashlib.sha256(data).hexdigest()[:12],
        "provider": "official source",
        "automatic": True,
        "resolvedAt": utc_iso(datetime.now(timezone.utc)),
    }
    with state_lock:
        theme_states[game_id] = metadata
        THEMES_FILE.write_text(json.dumps(theme_states, ensure_ascii=False, indent=2), encoding="utf-8")


def theme_loop():
    time.sleep(4)
    while True:
        if theme_refresh_lock.acquire(blocking=False):
            try:
                for game_id in GAME_IDS:
                    try:
                        url, title = discover_theme_from_feed(game_id)
                        if not url:
                            continue
                        with state_lock:
                            current_url = (theme_states.get(game_id) or {}).get("sourceUrl")
                        if current_url != url:
                            download_theme(game_id, url, title)
                    except Exception as exc:
                        print(f"Artwork refresh error ({game_id}): {exc}", flush=True)
            finally:
                theme_refresh_lock.release()
        with state_lock:
            incident = any(state["mode"] in {"incident", "recovery_grace"} for state in countdown_states.values())
        time.sleep(300 if incident else 1800)


def api_state():
    with state_lock:
        games = []
        for game_id, config in GAME_CONFIGS.items():
            status = game_statuses.get(game_id) or {
                "name": config["status_group"], "status": "unknown", "ready": False,
                "details": [], "maintenance": None,
            }
            countdown = countdown_snapshot_locked(game_id, bool(status.get("ready")))
            gameplay_cache = stream_caches[game_id]["gameplay"]
            maintenance_cache = stream_caches[game_id]["maintenance"]
            games.append({
                "id": game_id,
                "name": config["name"],
                "status": {
                    "status": status.get("status", "unknown"),
                    "ready": bool(status.get("ready")),
                    "details": [dict(item) for item in status.get("details", [])],
                    "maintenance": dict(status["maintenance"]) if status.get("maintenance") else None,
                },
                "countdown": countdown,
                "gameplayStreams": [dict(item) for item in gameplay_cache["data"]],
                "gameplayStreamsCheckedAt": gameplay_cache["checked_at"],
                "gameplayNextCountAt": gameplay_cache["next_count_at"],
                "maintenanceStreams": [dict(item) for item in maintenance_cache["data"]] if countdown["videosActive"] else [],
                "maintenanceStreamsCheckedAt": maintenance_cache["checked_at"],
                "maintenanceNextCountAt": maintenance_cache["next_count_at"],
                "theme": dict(theme_states.get(game_id) or {}),
            })
        accessories = []
        for category_id, config in ACCESSORY_GROUPS.items():
            snapshot = accessory_statuses.get(category_id) or {"title": config["title"], "ready": False, "groups": []}
            accessories.append({
                "id": category_id,
                "title": snapshot["title"],
                "ready": bool(snapshot.get("ready")),
                "groups": [{
                    "name": group["name"],
                    "status": group["status"],
                    "ready": group["ready"],
                    "details": [dict(item) for item in group.get("details", [])],
                } for group in snapshot.get("groups", [])],
            })
        platform = dict(platform_state)
    return {
        "generatedAt": utc_iso(datetime.now(timezone.utc)),
        "platform": platform,
        "games": games,
        "accessories": accessories,
        "statusRefreshSeconds": STATUS_INTERVAL,
        "streamRefreshMinSeconds": int(COUNT_MIN_SECONDS),
        "streamRefreshMaxSeconds": int(COUNT_MAX_SECONDS),
        "rosterRefreshSeconds": DISCOVERY_INTERVAL,
        "emptyDiscoveryRetrySeconds": EMPTY_DISCOVERY_RETRY_SECONDS,
        "publicMode": PUBLIC_MODE,
        "appVersion": APP_VERSION,
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "EpicAllInOne/1.0"

    def send_bytes(self, data, content_type, status=200, cache="no-store, no-cache, must-revalidate"):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        self.send_header("Pragma", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.send_header("X-Epic-Monitor-Version", APP_VERSION)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/healthz":
            payload = json.dumps({"ok": True, "service": "epic-games-all-in-one-monitor", "version": APP_VERSION}).encode("utf-8")
            self.send_bytes(payload, "application/json; charset=utf-8")
            return
        if parsed.path == "/api/state":
            query = urllib.parse.parse_qs(parsed.query)
            if query.get("force", ["0"])[0] == "1" and not PUBLIC_MODE:
                refresh_status_once()
            try:
                self.send_bytes(json.dumps(api_state(), ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
            except Exception as exc:
                self.send_bytes(json.dumps({"error": str(exc)}).encode("utf-8"), "application/json; charset=utf-8", 500)
            return
        if parsed.path in ("/", "/index.html"):
            self.send_bytes((ROOT / "index.html").read_bytes(), "text/html; charset=utf-8")
            return
        if parsed.path.startswith("/assets/"):
            name = Path(urllib.parse.unquote(parsed.path)).name
            candidate = ASSETS_DIR / name
            if candidate.is_file() and candidate.parent == ASSETS_DIR:
                content_type = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
                self.send_bytes(candidate.read_bytes(), content_type, cache="public, max-age=300")
            else:
                self.send_bytes(b"Not found", "text/plain; charset=utf-8", 404)
            return
        if parsed.path == "/favicon.ico":
            self.send_bytes(b"", "image/x-icon", 204)
            return
        self.send_bytes(b"Not found", "text/plain; charset=utf-8", 404)

    def log_message(self, fmt, *args):
        print("[%s] %s" % (self.log_date_time_string(), fmt % args), flush=True)


def main():
    global SERVER_PORT, NOTIFY_ENABLED
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8879")))
    parser.add_argument("--notify", action="store_true")
    args = parser.parse_args()
    SERVER_PORT = args.port
    NOTIFY_ENABLED = args.notify
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    threading.Thread(target=status_loop, daemon=True, name="EpicStatusMonitor").start()
    threading.Thread(target=stream_scheduler_loop, daemon=True, name="EpicStreamScheduler").start()
    threading.Thread(target=theme_loop, daemon=True, name="EpicArtworkResolver").start()
    print(f"Epic Games all-in-one monitor running at http://{args.host}:{args.port}/", flush=True)
    print("Seven game rosters, incident workflows, and all official service categories are active.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
