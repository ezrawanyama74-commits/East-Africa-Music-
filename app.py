import json
import os
import re
import threading
import time
from urllib.parse import quote_plus
from flask import Flask, render_template, jsonify, request, send_from_directory
import yt_dlp

app = Flask(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LIB_DIR = os.path.join(BASE_DIR, "offline_library")
AUDIO_DIR = os.path.join(LIB_DIR, "audio")
INDEX_FILE = os.path.join(LIB_DIR, "catalog.json")

CATEGORIES = {
    "all_eam": {
        "label": "All East Africa & Vibes",
        "audio_q": "latest east african bongo flava swahili music official audio",
    },
    "bongo_tz": {
        "label": "Tanzania & Bongo",
        "audio_q": "latest tanzania bongo flava songs official audio",
    },
    "swahili": {
        "label": "Swahili Music",
        "audio_q": "new swahili music kenya tanzania official audio",
    },
    "central_cee": {
        "label": "Central Cee",
        "audio_q": "Central Cee latest audio",
    },
    "drill": {
        "label": "Drill",
        "audio_q": "latest UK drill afro drill official audio",
    },
    "worship": {
        "label": "Worship",
        "audio_q": "latest swahili gospel worship songs official audio",
    },
}

state_lock = threading.Lock()
stream_cache = {}
pause_sync_until = 0.0

worker_state = {
    "running": False,
    "category": "all_eam",
    "query": "",
    "status": "Idle",
    "downloaded_count": 0,
    "current_item": "",
}


def load_library_index():
    os.makedirs(AUDIO_DIR, exist_ok=True)
    if not os.path.exists(INDEX_FILE):
        return []
    try:
        with open(INDEX_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return [x for x in data if x.get("media_type", "audio") == "audio"] if isinstance(data, list) else []
    except Exception:
        return []


def save_library_index(items):
    os.makedirs(AUDIO_DIR, exist_ok=True)
    with open(INDEX_FILE, "w", encoding="utf-8") as f:
        json.dump(items, f, indent=2, ensure_ascii=False)


def find_offline_record(vid_id: str):
    for item in load_library_index():
        if item.get("id") == vid_id:
            full_path = os.path.join(LIB_DIR, item.get("local_path", ""))
            if item.get("local_path") and os.path.exists(full_path):
                return item
    return None


def format_duration(seconds):
    if not seconds:
        return "Full"
    mins, secs = divmod(int(seconds), 60)
    return f"{mins}:{secs:02d}"


def make_platform_links(artist: str, title: str, vid_id: str):
    q = quote_plus(f"{artist} {title}".strip())
    return {
        "youtube": f"https://www.youtube.com/watch?v={vid_id}",
        "facebook": f"https://www.facebook.com/search/videos/?q={q}",
        "tiktok": f"https://www.tiktok.com/search?q={q}",
        "spotify": f"https://open.spotify.com/search/{q}",
        "audiomack": f"https://audiomack.com/search?q={q}",
    }


def audio_format() -> str:
    return "bestaudio[ext=m4a]/bestaudio[ext=webm]/bestaudio/best"


def resolve_audio_stream_url(vid_id: str):
    cache_key = f"audio:{vid_id}"
    now = time.time()
    with state_lock:
        cached = stream_cache.get(cache_key)
        if cached and cached["expires_at"] > now:
            return cached["url"]

    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "format": audio_format(),
        "socket_timeout": 8,
        "retries": 1,
        "extractor_retries": 1,
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(f"https://www.youtube.com/watch?v={vid_id}", download=False)
        url = info.get("url")
        if not url and info.get("requested_formats"):
            url = info["requested_formats"][0].get("url")

    if url:
        with state_lock:
            stream_cache[cache_key] = {"url": url, "expires_at": now + 900}
    return url


def download_and_store_audio(vid_id: str, title: str, artist: str, duration: str):
    existing = find_offline_record(vid_id)
    if existing:
        return existing

    os.makedirs(AUDIO_DIR, exist_ok=True)
    safe_id = re.sub(r"[^a-zA-Z0-9_-]", "_", vid_id)
    out_template = os.path.join(AUDIO_DIR, f"{safe_id}.%(ext)s")

    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "outtmpl": out_template,
        "format": audio_format(),
        "concurrent_fragment_downloads": 4,
        "socket_timeout": 10,
        "retries": 1,
    }

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(f"https://www.youtube.com/watch?v={vid_id}", download=True)
        saved_path = ydl.prepare_filename(info)
        if not os.path.exists(saved_path):
            for fname in os.listdir(AUDIO_DIR):
                if fname.startswith(safe_id + "."):
                    saved_path = os.path.join(AUDIO_DIR, fname)
                    break

    rel_path = os.path.relpath(saved_path, LIB_DIR).replace("\\", "/")
    record = {
        "id": vid_id,
        "title": title,
        "artist": artist,
        "duration": duration or format_duration(info.get("duration")),
        "media_type": "audio",
        "artwork": f"https://i.ytimg.com/vi/{vid_id}/hqdefault.jpg",
        "local_path": rel_path,
        "offline_url": f"/offline-media/{rel_path}",
        "saved_at": int(time.time()),
        "links": make_platform_links(artist, title, vid_id),
    }

    with state_lock:
        library = load_library_index()
        library = [x for x in library if x.get("id") != vid_id]
        library.insert(0, record)
        save_library_index(library)

    return record


def build_query_term(cat: str, q: str, page: int = 1) -> str:
    if q:
        base = f"{q} official audio"
    else:
        preset = CATEGORIES.get(cat, CATEGORIES["all_eam"])
        base = preset["audio_q"]

    suffixes = [
        "latest",
        "new release 2026",
        "trending audio",
        "official audio",
        "new song",
        "remix audio",
    ]
    extra = suffixes[(max(1, page) - 1) % len(suffixes)]
    return f"{base} {extra}"


def continuous_scrape_and_store():
    seen_in_session = set()
    cycle = 1

    while True:
        with state_lock:
            if not worker_state["running"]:
                worker_state["status"] = "Stopped"
                worker_state["current_item"] = ""
                return
            cat = worker_state["category"]
            custom_q = worker_state["query"]
            wait_for_play = max(0.0, pause_sync_until - time.time())

        if wait_for_play > 0:
            with state_lock:
                worker_state["status"] = "Prioritizing audio playback..."
            time.sleep(min(wait_for_play, 1.5))
            continue

        if len(seen_in_session) > 600:
            seen_in_session.clear()

        search_term = build_query_term(cat, custom_q, cycle)
        limit_n = 20 + ((cycle - 1) % 5) * 8

        with state_lock:
            worker_state["status"] = f"Scraping latest #{cycle}: {search_term}"

        try:
            ydl_opts = {
                "quiet": True,
                "no_warnings": True,
                "extract_flat": True,
                "skip_download": True,
                "socket_timeout": 8,
            }
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(f"ytsearch{limit_n}:{search_term}", download=False)
                entries = (info or {}).get("entries") or []
        except Exception as exc:
            with state_lock:
                worker_state["status"] = f"Retrying scrape: {exc}"
            time.sleep(3)
            continue

        for row in entries:
            with state_lock:
                if not worker_state["running"]:
                    worker_state["status"] = "Stopped"
                    worker_state["current_item"] = ""
                    return
                wait_for_play = max(0.0, pause_sync_until - time.time())

            if wait_for_play > 0:
                time.sleep(1.2)

            vid_id = row.get("id")
            if not vid_id:
                continue

            raw_dur = row.get("duration") or 0
            if raw_dur and raw_dur > 600:
                continue

            if vid_id in seen_in_session:
                continue
            seen_in_session.add(vid_id)

            title = row.get("title") or "Untitled"
            artist = row.get("uploader") or row.get("channel") or "East Africa Music"
            dur = format_duration(raw_dur)

            with state_lock:
                worker_state["status"] = "Saving latest audio offline..."
                worker_state["current_item"] = title

            try:
                download_and_store_audio(vid_id, title, artist, dur)
                with state_lock:
                    worker_state["downloaded_count"] += 1
            except Exception:
                continue

            time.sleep(0.8)

        cycle += 1
        time.sleep(1.5)


@app.route("/")
def home():
    return render_template("index.html", categories=CATEGORIES)


@app.route("/sw.js")
def service_worker():
    return send_from_directory("static", "sw.js", mimetype="application/javascript")


@app.route("/manifest.json")
def web_manifest():
    return send_from_directory("static", "manifest.json", mimetype="application/manifest+json")


@app.route("/offline-media/<path:filepath>")
def serve_offline_media(filepath):
    return send_from_directory(LIB_DIR, filepath, as_attachment=False)


@app.route("/api/stream")
def api_stream():
    global pause_sync_until
    vid_id = request.args.get("id", "").strip()
    if not re.match(r"^[a-zA-Z0-9_-]{6,20}$", vid_id):
        return jsonify({"error": "Invalid ID"}), 400

    with state_lock:
        pause_sync_until = time.time() + 6.0

    offline_rec = find_offline_record(vid_id)
    if offline_rec:
        return jsonify({
            "stream_url": offline_rec["offline_url"],
            "title": offline_rec["title"],
            "duration": offline_rec.get("duration", "Full"),
            "source": "offline",
        })

    try:
        url = resolve_audio_stream_url(vid_id)
        if not url:
            return jsonify({"error": "No direct audio stream found"}), 404
        return jsonify({"stream_url": url, "source": "stream"})
    except Exception as exc:
        return jsonify({"error": str(exc)}), 502


@app.route("/api/offline-library")
def api_offline_library():
    with state_lock:
        items = load_library_index()
        st = dict(worker_state)
    return jsonify({"items": items, "worker": st})


@app.route("/api/auto-sync/start", methods=["POST"])
def api_auto_sync_start():
    payload = request.get_json(silent=True) or {}
    cat = str(payload.get("cat", "all_eam"))
    q = str(payload.get("q", "")).strip()

    with state_lock:
        worker_state["category"] = cat
        worker_state["query"] = q
        worker_state["status"] = "Running continuous latest-music scrape..."
        already_running = worker_state["running"]
        worker_state["running"] = True

    if not already_running:
        t = threading.Thread(target=continuous_scrape_and_store, daemon=True)
        t.start()

    with state_lock:
        return jsonify({"ok": True, "worker": dict(worker_state)})


@app.route("/api/auto-sync/stop", methods=["POST"])
def api_auto_sync_stop():
    with state_lock:
        worker_state["running"] = False
        worker_state["status"] = "Stopped"
        return jsonify({"ok": True, "worker": dict(worker_state)})


@app.route("/api/save-now", methods=["POST"])
def api_save_now():
    global pause_sync_until
    payload = request.get_json(silent=True) or {}
    vid_id = str(payload.get("id", "")).strip()
    title = str(payload.get("title", "EAM_Track")).strip()
    artist = str(payload.get("artist", "East Africa Music")).strip()
    duration = str(payload.get("duration", "Full")).strip()

    if not re.match(r"^[a-zA-Z0-9_-]{6,20}$", vid_id):
        return jsonify({"error": "Invalid ID"}), 400

    with state_lock:
        pause_sync_until = time.time() + 5.0

    try:
        record = download_and_store_audio(vid_id, title, artist, duration)
        return jsonify({"ok": True, "item": record})
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/api/list")
def api_list():
    cat = request.args.get("cat", "all_eam")
    q = request.args.get("q", "").strip()
    try:
        page = max(1, int(request.args.get("page", "1")))
    except ValueError:
        page = 1

    term = build_query_term(cat, q, page)
    fetch_count = min(40, 14 + page * 4)

    try:
        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": True,
            "skip_download": True,
            "socket_timeout": 8,
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(f"ytsearch{fetch_count}:{term}", download=False)
            entries = (info or {}).get("entries") or []

        with state_lock:
            saved_ids = {x.get("id") for x in load_library_index()}

        items = []
        for row in entries:
            vid_id = row.get("id")
            if not vid_id:
                continue
            raw_dur = row.get("duration") or 0
            if raw_dur and raw_dur > 600:
                continue
            title = row.get("title") or "Untitled"
            artist = row.get("uploader") or row.get("channel") or "East Africa Music"
            items.append({
                "id": vid_id,
                "title": title,
                "artist": artist,
                "artwork": f"https://i.ytimg.com/vi/{vid_id}/hqdefault.jpg",
                "duration": format_duration(raw_dur),
                "media_type": "audio",
                "saved_offline": vid_id in saved_ids,
                "links": make_platform_links(artist, title, vid_id),
            })
        return jsonify(items)
    except Exception as exc:
        return jsonify({"error": str(exc)}), 502


if __name__ == "__main__":
    os.makedirs(AUDIO_DIR, exist_ok=True)
    app.run(host="127.0.0.1", port=5050, debug=False, threaded=True)
