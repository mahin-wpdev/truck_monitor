"""
main.py — ট্রাক ড্রাইভার মনিটরিং সিস্টেম
Flask সার্ভার — সব মডিউল একত্রিত
চালান: python main.py [--port COM3] [--mock]
"""
import os
import sys
import hashlib
import json
import queue
import time
import threading
import logging
import argparse
from datetime import datetime
from flask import Flask, render_template, request, jsonify, Response, session

# Ensure UTF-8 output on Windows
if sys.stdout.encoding != 'utf-8':
    sys.stdout.reconfigure(encoding='utf-8')

# ── নিজের মডিউল ──
sys.path.insert(0, os.path.dirname(__file__))
from database      import (init_db, get_driver_by_license, add_login_attempt,
                            count_recent_fails, create_session, update_session,
                            get_today_drive_sec, get_weekly_drive_sec,
                            get_session_logs, add_log, get_all_drivers,
                            update_driver_face, get_sessions_history, get_conn,
                            add_driver)
from face_engine       import FaceEngine
from hours_engine      import HoursEngine
from hardware_controller import HardwareController
from config            import Config
# # Admin Authentication (simple inline implementation)
from functools import wraps
from flask import render_template as flask_render_template, redirect as flask_redirect, url_for as flask_url_for

def admin_required(func):
    """Decorator to require admin authentication"""
    @wraps(func)
    def wrapper(*args, **kwargs):
        if not session.get('admin_logged_in'):
            if request.path.startswith('/api/'):
                return jsonify(ok=False, message='Admin authentication required'), 401
            return flask_redirect(flask_url_for('admin_login'))
        return func(*args, **kwargs)
    return wrapper

def init_admin_auth(app, get_config_func, set_config_func):
    """Initialize admin authentication routes"""
    from hashlib import sha256

    ADMIN_LOGGED_IN_KEY = 'admin_logged_in'
    ADMIN_PASSWORD_HASH_KEY = 'admin_password_hash'

    @app.route('/admin/login', methods=['GET', 'POST'])
    def admin_login():
        if request.method == 'GET':
            if session.get(ADMIN_LOGGED_IN_KEY):
                return flask_redirect(flask_url_for('admin_dashboard'))
            return flask_render_template('admin_login.html')
        data = request.get_json() if request.is_json else request.form
        password = data.get('password', '')
        if not password:
            return jsonify(ok=False, message='Password required'), 400
        stored_hash = get_config_func(ADMIN_PASSWORD_HASH_KEY)
        if not stored_hash:
            logger.warning("[AdminAuth] No admin password set in config")
            return jsonify(ok=False, message='Admin password not configured'), 403
        if sha256(password.encode()).hexdigest() == stored_hash:
            session[ADMIN_LOGGED_IN_KEY] = True
            logger.info("[AdminAuth] Admin login successful")
            if request.is_json:
                return jsonify(ok=True, message='Login successful')
            return flask_redirect(flask_url_for('admin_dashboard'))
        else:
            logger.warning("[AdminAuth] Invalid admin password attempted")
            if request.is_json:
                return jsonify(ok=False, message='Invalid password'), 401
            return flask_render_template('admin_login.html', error='Invalid password'), 401

    @app.route('/admin/logout', methods=['POST'])
    def admin_logout():
        session.pop(ADMIN_LOGGED_IN_KEY, None)
        logger.info("[AdminAuth] Admin logged out")
        if request.is_json:
            return jsonify(ok=True, message='Logged out')
        return flask_redirect(flask_url_for('admin_login'))

    @app.route('/api/admin/setup', methods=['POST'])
    def admin_setup():
        data = request.json or {}
        password = data.get('password', '')
        if len(password) < 6:
            return jsonify(ok=False, message='Password must be at least 6 characters'), 400
        existing_hash = get_config_func(ADMIN_PASSWORD_HASH_KEY)
        if existing_hash:
            return jsonify(ok=False, message='Admin password already set. Use /admin/login'), 403
        password_hash = sha256(password.encode()).hexdigest()
        set_config_func(ADMIN_PASSWORD_HASH_KEY, password_hash)
        logger.info("[AdminAuth] Initial admin password created")
        return jsonify(ok=True, message='Admin password set. You can now login.')  # moved to main.py

# ── Logging ──
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(), logging.FileHandler("data/system.log", encoding="utf-8")]
)
logger = logging.getLogger(__name__)

# ── Flask App ──
app = Flask(__name__, template_folder="templates", static_folder="static")
app.secret_key = os.urandom(24)

# ── Global State ──
config = Config()  # Initialize config FIRST
face_engine = FaceEngine(tolerance=config.get_float('face_tolerance', 0.50))
hw = HardwareController()
FACES_DIR = os.path.join(os.path.dirname(__file__), "faces")
current_session = {
    "driver":     None,
    "session_id": None,
    "hours":      None,
}
event_queues = []   # SSE clients
event_queues_lock = threading.Lock()  # Protects event_queues list
app_start_time = time.time()  # For health check uptime
_session_lock = threading.RLock()  # Thread-safe session operations (reentrant)

# Initialize admin authentication
init_admin_auth(app, config.get, config.set)


def hash_pin(pin): return hashlib.sha256(str(pin).encode()).hexdigest()


# ── SSE Event Broadcast ───────────────────────────────────────────

def broadcast(event_type, data):
    msg = f"event: {event_type}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
    dead = []
    with event_queues_lock:
        for q in event_queues:
            try:
                q.put_nowait(msg)
            except queue.Full:
                dead.append(q)
            except Exception as e:
                logger.warning(f"[Broadcast] Failed to send to queue: {e}")
                dead.append(q)
        for q in dead:
            if q in event_queues:
                event_queues.remove(q)


def on_hours_event(event_type, data):
    """HoursEngine callback → SSE + Hardware LED"""
    snap = data.get("snapshot", {})

    if event_type == "driving_started":
        hw.set_driving()
    elif event_type == "rest_started":
        hw.set_warning(flash=True)
    elif event_type == "rest_complete":
        hw.set_driving() if snap.get("state") == "idle" else None
        hw.set_off()
    elif event_type == "day_ended":
        hw.set_off()
    elif event_type == "limit_reached":
        hw.set_blocked()
    elif event_type == "warning":
        hw.set_warning(flash=False)

    # Session DB আপডেট (thread-safe)
    drv, sid, _ = _get_session_values()
    if sid and drv:
        update_session(sid, snap.get("total_drive_sec", 0), snap.get("total_rest_sec", 0),
                       "blocked" if event_type == "limit_reached" else "active")
        if event_type in ("warning", "limit_reached"):
            add_log(sid, drv["id"], "alert", data.get("message", event_type))

    broadcast(event_type, data)


# ── Routes: Auth ──────────────────────────────────────────────────

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/verify/license", methods=["POST"])
def verify_license():
    data = request.json
    license_no = (data.get("license") or "").strip().upper()
    if not license_no:
        return jsonify(ok=False, message="লাইসেন্স নম্বর দিন")

    # বেশি ব্যর্থ চেষ্টা
    fails = count_recent_fails(license_no, minutes=5)
    if fails >= 5:
        return jsonify(ok=False, message="অনেক ব্যর্থ চেষ্টা। ৫ মিনিট অপেক্ষা করুন।")

    driver = get_driver_by_license(license_no)
    if not driver:
        add_login_attempt(license_no, False, "লাইসেন্স পাওয়া যায়নি")
        return jsonify(ok=False, message="এই লাইসেন্স নম্বর নিবন্ধিত নয়")

    # অন্য ড্রাইভার লগইন আছে কিনা (thread-safe)
    with _session_lock:
        current_driver = current_session.get("driver")
    if current_driver and current_driver["license"] != license_no:
        return jsonify(ok=False, message=f"এখন {current_driver['name']} লগইন আছেন। আগে লগআউট করুন।")

    return jsonify(ok=True, driver={
        "name":    driver["name"],
        "vehicle": driver["vehicle"],
        "license": driver["license"],
        "has_face": bool(driver.get("face_file")),
    })


@app.route("/api/verify/pin", methods=["POST"])
def verify_pin():
    data = request.json
    license_no = (data.get("license") or "").strip().upper()
    pin        = str(data.get("pin") or "").strip()

    driver = get_driver_by_license(license_no)
    if not driver:
        return jsonify(ok=False, message="ড্রাইভার পাওয়া যায়নি")

    fails = count_recent_fails(license_no, minutes=5)
    if fails >= 3:
        hw.set_error()
        return jsonify(ok=False, message="অনেক ব্যর্থ PIN চেষ্টা। ৫ মিনিট অপেক্ষা করুন।")

    if hash_pin(pin) != driver["pin_hash"]:
        add_login_attempt(license_no, False, "ভুল PIN")
        hw.set_error()
        remaining = 3 - (fails + 1)
        return jsonify(ok=False, message=f"ভুল PIN। আর {remaining} বার চেষ্টা করতে পারবেন।")

    return jsonify(ok=True, message="PIN সঠিক")


@app.route("/api/verify/face", methods=["POST"])
def verify_face():
    data = request.json
    license_no = (data.get("license") or "").strip().upper()
    image_b64  = data.get("image", "")

    driver = get_driver_by_license(license_no)
    if not driver:
        return jsonify(ok=False, message="ড্রাইভার পাওয়া যায়নি")

    matched, confidence, message = face_engine.verify_from_b64(license_no, image_b64)

    if not matched:
        add_login_attempt(license_no, False, f"মুখ মেলেনি: {message}")
        hw.set_error()
        return jsonify(ok=False, message=message, confidence=confidence)

    # লগইন সফল
    add_login_attempt(license_no, True)
    return jsonify(ok=True, message=message, confidence=confidence)


@app.route("/api/login", methods=["POST"])
def login():
    """৩ ধাপ পাস করার পর চূড়ান্ত লগইন"""
    data = request.json
    license_no = (data.get("license") or "").strip().upper()

    driver = get_driver_by_license(license_no)
    if not driver:
        return jsonify(ok=False, message="ড্রাইভার পাওয়া যায়নি")

    # Atomically clean up any existing session and set new session
    with _session_lock:
        _cleanup_session()

        # আজকের ও সাপ্তাহিক ড্রাইভিং লোড করুন
        today_sec  = get_today_drive_sec(driver["id"])
        weekly_sec = get_weekly_drive_sec(driver["id"])

        # Session তৈরি
        sid = create_session(driver["id"], weekly_sec)

        # HoursEngine তৈরি
        hours = HoursEngine(
            config=config,
            daily_sec=today_sec,
            weekly_sec=weekly_sec,
            on_event=on_hours_event,
        )

        # Set session values under lock
        _set_session_values(dict(driver), sid, hours)

    # face engine এ এই ড্রাইভার আছে কিনা নিশ্চিত করুন
    face_engine.load_known_faces([dict(driver)])

    hw.set_login_success()
    add_log(sid, driver["id"], "info", f"লগইন সফল — {driver['name']} ({license_no})")

    logger.info(f"[Login] {driver['name']} ({license_no}) | আজ: {today_sec//3600}h | সপ্তাহ: {weekly_sec//3600}h")

    return jsonify(ok=True, driver={
        "name":       driver["name"],
        "license":    driver["license"],
        "vehicle":    driver["vehicle"],
        "today_sec":  today_sec,
        "weekly_sec": weekly_sec,
    }, snapshot=hours.snapshot())


@app.route("/api/logout", methods=["POST"])
def logout():
    _cleanup_session()
    broadcast("logout", {"message": "লগআউট সম্পন্ন"})
    return jsonify(ok=True)


def _cleanup_session():
    """Thread-safe session cleanup: end session, update DB, clear state, turn off hardware."""
    # Capture and clear session state under lock
    with _session_lock:
        drv = current_session.get("driver")
        sid = current_session.get("session_id")
        hours = current_session.get("hours")
        # Clear immediately to prevent races
        current_session["driver"] = None
        current_session["session_id"] = None
        current_session["hours"] = None

    # End session and update DB outside lock
    if hours:
        hours.end_day()
        if sid and drv:
            snap = hours.snapshot()
            update_session(sid, snap["total_drive_sec"], snap["total_rest_sec"], "completed")
            add_log(sid, drv["id"], "info", f"সেশন শেষ: {snap['total_drive_fmt']}")
    hw.set_off()


def _get_session_values():
    """Thread-safe get all session values"""
    with _session_lock:
        return (
            current_session.get("driver"),
            current_session.get("session_id"),
            current_session.get("hours"),
        )


def _set_session_values(driver, session_id, hours):
    """Thread-safe set all session values"""
    with _session_lock:
        current_session["driver"] = driver
        current_session["session_id"] = session_id
        current_session["hours"] = hours


# ── Routes: Driving Control ───────────────────────────────────────

@app.route("/api/drive/start", methods=["POST"])
def drive_start():
    drv, sid, hours = _get_session_values()
    if not hours:
        return jsonify(ok=False, message="লগইন করুন")

    ok, reason = hours.start_driving()
    if ok and drv and sid:
        add_log(sid, drv["id"], "drive", "ড্রাইভিং শুরু হয়েছে")
    return jsonify(ok=ok, message=reason, snapshot=hours.snapshot())


@app.route("/api/drive/stop", methods=["POST"])
def drive_stop():
    drv, sid, hours = _get_session_values()
    if not hours:
        return jsonify(ok=False, message="লগইন করুন")

    hours.stop_driving("manual")
    hw.set_off()
    if drv and sid:
        add_log(sid, drv["id"], "info", "ড্রাইভিং থামানো হয়েছে")
        update_session(sid, hours.total_drive_sec, hours.total_rest_sec)
    return jsonify(ok=True, snapshot=hours.snapshot())


@app.route("/api/drive/rest", methods=["POST"])
def drive_rest():
    drv, sid, hours = _get_session_values()
    if not hours:
        return jsonify(ok=False, message="লগইন করুন")

    ok, reason = hours.start_rest()
    if not ok:
        return jsonify(ok=False, message=reason, snapshot=hours.snapshot())

    hw.set_warning()
    if drv and sid:
        add_log(sid, drv["id"], "rest", "বিশ্রাম শুরু হয়েছে")
    return jsonify(ok=True, snapshot=hours.snapshot())


@app.route("/api/drive/end", methods=["POST"])
def drive_end():
    drv, sid, hours = _get_session_values()
    if not hours:
        return jsonify(ok=False, message="লগইন করুন")

    hours.end_day()
    hw.set_off()
    snap = hours.snapshot()
    if drv and sid:
        add_log(sid, drv["id"], "info", f"কর্মদিবস শেষ — মোট: {snap['total_drive_fmt']}")
        update_session(sid, snap["total_drive_sec"], snap["total_rest_sec"], "completed")
    return jsonify(ok=True, snapshot=snap)


# ── Routes: Status & SSE ──────────────────────────────────────────

@app.route("/api/status")
def status():
    drv, _, hours = _get_session_values()
    return jsonify({
        "logged_in":  drv is not None,
        "driver":     drv,
        "snapshot":   hours.snapshot() if hours else None,
        "hw_mode":    "mock" if hw.is_mock else "hardware",
        "hw_state":   hw.current_state,
        "face_mode":  "mock" if face_engine.is_mock else "ai",
    })


@app.route("/api/events")
def sse_events():
    """Server-Sent Events — UI রিয়েল-টাইম আপডেট"""
    q = queue.Queue(maxsize=50)
    with event_queues_lock:
        event_queues.append(q)

    def generate():
        try:
            # সংযোগের সময় বর্তমান অবস্থা পাঠান
            drv, _, hours = _get_session_values()
            if hours:
                snap = hours.snapshot()
                yield f"event: status\ndata: {json.dumps({'snapshot': snap}, ensure_ascii=False)}\n\n"

            yield "event: connected\ndata: {}\n\n"

            while True:
                try:
                    msg = q.get(timeout=30)
                    yield msg
                except queue.Empty:
                    yield ": ping\n\n"  # keep-alive
        finally:
            with event_queues_lock:
                if q in event_queues:
                    event_queues.remove(q)

    return Response(generate(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ── Routes: Logs & History ────────────────────────────────────────

@app.route("/api/logs")
def logs():
    sid = current_session.get("session_id")
    if not sid:
        return jsonify(logs=[])
    return jsonify(logs=get_session_logs(sid, limit=100))


@app.route("/api/history")
def history():
    drv = current_session.get("driver")
    if not drv:
        return jsonify(history=[])
    return jsonify(history=get_sessions_history(drv["id"], limit=20))


# ── Routes: Admin ─────────────────────────────────────────────────

@app.route("/api/admin/drivers")
@admin_required
def admin_drivers():
    drivers = get_all_drivers()
    return jsonify(drivers=drivers)


@app.route("/api/admin/register_face", methods=["POST"])
@admin_required
def register_face():
    """ড্রাইভারের মুখের ছবি নিবন্ধন করুন"""
    data = request.json
    license_no = (data.get("license") or "").strip().upper()
    image_b64  = data.get("image", "")

    driver = get_driver_by_license(license_no)
    if not driver:
        return jsonify(ok=False, message="ড্রাইভার পাওয়া যায়নি")

    filename, ok, message = face_engine.save_driver_face(license_no, image_b64)
    if ok:
        update_driver_face(license_no, filename)
        face_engine.load_known_faces(get_all_drivers())

    return jsonify(ok=ok, message=message, filename=filename)


@app.route("/api/admin/add_driver", methods=["POST"])
@admin_required
def add_driver_admin():
    """নতুন ড্রাইভার যোগ করুন"""
    data = request.json
    license_no = (data.get("license") or "").strip().upper()
    name = data.get("name", "").strip()
    pin = data.get("pin", "").strip()
    vehicle = data.get("vehicle", "").strip()

    if not all([license_no, name, pin, vehicle]):
        return jsonify(ok=False, message="সব ফিল্ড প্রয়োজন")

    # Validate PIN format (4 digits)
    if not (pin.isdigit() and len(pin) == 4):
        return jsonify(ok=False, message="PIN অবশ্যই ৪ ডিজিটের হতে হবে"), 400

    # Check if driver exists
    if get_driver_by_license(license_no):
        return jsonify(ok=False, message="এই লাইসেন্স নম্বর ইতিমধ্যে আছে")

    pin_hash = hashlib.sha256(pin.encode()).hexdigest()
    ok = add_driver(license_no, name, pin_hash, vehicle)
    if ok:
        face_engine.load_known_faces(get_all_drivers())
        return jsonify(ok=True, message="ড্রাইভার সফলভাবে যোগ করা হয়েছে")
    else:
        return jsonify(ok=False, message="ড্রাইভার যোগ করতে ব্যর্থ হয়েছে")


@app.route("/api/admin/logs")
@admin_required
def admin_logs():
    """সিস্টেম লগ পড়ুন"""
    limit = request.args.get("limit", 100, type=int)
    conn = None
    try:
        conn = get_conn()
        c = conn.cursor()
        c.execute("""
            SELECT l.*, d.name, d.license
            FROM logs l
            LEFT JOIN drivers d ON l.driver_id = d.id
            ORDER BY l.timestamp DESC
            LIMIT ?
        """, (limit,))
        rows = c.fetchall()
        logs = [dict(row) for row in rows]
        return jsonify(logs=logs)
    except Exception as e:
        logger.error(f"[Admin] Failed to fetch logs: {e}")
        return jsonify(logs=[], error=str(e)), 500
    finally:
        if conn:
            conn.close()


@app.route("/api/admin/delete_driver/<license_no>", methods=["DELETE"])
@admin_required
def delete_driver(license_no):
    """ড্রাইভার ডিলিট করুন"""
    license_no = license_no.upper()
    conn = get_conn()
    c = conn.cursor()
    # Get driver ID first to delete related records
    c.execute("SELECT id FROM drivers WHERE license = ?", (license_no,))
    row = c.fetchone()
    if not row:
        conn.close()
        return jsonify(ok=False, message="ড্রাইভার পাওয়া যায়নি")

    driver_id = row["id"]
    # Delete logs and sessions first (FK constraints)
    c.execute("DELETE FROM logs WHERE driver_id = ?", (driver_id,))
    c.execute("DELETE FROM sessions WHERE driver_id = ?", (driver_id,))
    # Delete driver
    c.execute("DELETE FROM drivers WHERE license = ?", (license_no,))
    conn.commit()
    conn.close()

    # Remove face file if exists
    face_path = os.path.join(FACES_DIR, f"{license_no}.jpg")
    if os.path.exists(face_path):
        try:
            os.remove(face_path)
        except Exception as e:
            logger.error(f"[Admin] Failed to remove face file {face_path}: {e}")

    face_engine.load_known_faces(get_all_drivers())
    return jsonify(ok=True, message="ড্রাইভার ডিলিট হয়েছে")


@app.route("/api/admin/stats")
@admin_required
def admin_stats():
    """সিস্টেম স্টেটিস্টিক্স"""
    conn = None
    try:
        conn = get_conn()
        c = conn.cursor()

        # Total drivers
        c.execute("SELECT COUNT(*) as count FROM drivers WHERE active = 1")
        total_drivers = c.fetchone()["count"]

        # Total sessions today
        today = datetime.now().strftime("%Y-%m-%d")
        c.execute("SELECT COUNT(*) as count FROM sessions WHERE date = ?", (today,))
        sessions_today = c.fetchone()["count"]

        # Total drive time today (seconds)
        c.execute("SELECT SUM(total_drive_sec) as total FROM sessions WHERE date = ?", (today,))
        drive_seconds = c.fetchone()["total"] or 0
        drive_hours = round(drive_seconds / 3600, 2)

        # Calculate server uptime
        uptime_seconds = int(time.time() - app_start_time)
        days, rem = divmod(uptime_seconds, 86400)
        hours, rem = divmod(rem, 3600)
        minutes, seconds = divmod(rem, 60)
        if days > 0:
            uptime_str = f"{days}d {hours}h {minutes}m"
        else:
            uptime_str = f"{hours}:{minutes:02d}:{seconds:02d}"

        return jsonify({
            "total_drivers": total_drivers,
            "sessions_today": sessions_today,
            "drive_hours_today": drive_hours,
            "server_uptime": uptime_str,
            "face_recognition": "active" if not face_engine.is_mock else "mock",
            "hardware": "mock" if not hw.is_mock else "real"
        })
    except Exception as e:
        logger.error(f"[Admin] Failed to fetch stats: {e}")
        return jsonify(error=str(e)), 500
    finally:
        if conn:
            conn.close()


# ── Admin Config Endpoints ─────────────────────────────────────────

@app.route("/api/admin/config")
@admin_required
def admin_config_get():
    """Get all configuration as JSON"""
    # Return hours limits from config object
    hours_cfg = config.get_hours_config()
    # Also include the warning hours separately for UI
    hours_cfg['warn_weekly_hours'] = config.get_int('warn_weekly_hours')
    # Add other configs
    other_cfg = {
        "face_tolerance": config.get_float('face_tolerance'),
        "hardware_mock": config.get_bool('hardware_mock'),
        "arduino_port": config.get('arduino_port', ''),
    }
    return jsonify(hours=hours_cfg, other=other_cfg)


@app.route("/api/admin/config", methods=["POST"])
@admin_required
def admin_config_set():
    """Update configuration values"""
    data = request.json
    changed = []

    # Update hours limit configs
    for key in ['daily_limit_sec', 'cont_limit_sec', 'weekly_limit_sec', 'rest_required_sec', 'warn_before_sec', 'warn_weekly_hours']:
        if key in data:
            try:
                val = int(data[key])
                if val > 0:
                    config.set(key, val)
                    changed.append(key)
            except (ValueError, TypeError):
                return jsonify(ok=False, message=f"Invalid value for {key}"), 400

    # Other configs
    if 'face_tolerance' in data:
        try:
            val = float(data['face_tolerance'])
            if 0 <= val <= 1:
                config.set('face_tolerance', val)
                changed.append('face_tolerance')
        except ValueError:
            return jsonify(ok=False, message="Invalid face_tolerance"), 400

    if 'hardware_mock' in data:
        val = data['hardware_mock']
        # Proper boolean conversion
        if isinstance(val, bool):
            bool_val = val
        elif isinstance(val, int):
            bool_val = val == 1
        elif isinstance(val, str):
            bool_val = val.lower() in ('1', 'true', 'yes', 'on')
        else:
            bool_val = bool(val)
        config.set('hardware_mock', 1 if bool_val else 0)
        changed.append('hardware_mock')

    if 'arduino_port' in data:
        config.set('arduino_port', str(data['arduino_port']))
        changed.append('arduino_port')

    if changed:
        logger.info(f"[Config] Updated: {', '.join(changed)}")
        # Apply hardware configuration changes to running controller
        if 'hardware_mock' in changed or 'arduino_port' in changed:
            new_mock = config.get_bool('hardware_mock')
            hw.mock = new_mock
            if not new_mock:
                # Switching to real hardware - set port and try to connect
                new_port = config.get('arduino_port', '')
                if new_port and new_port != hw.port:
                    hw.port = new_port
                hw.connect()
            else:
                # Switching to mock - disconnect real hardware if connected
                if hw._connected:
                    hw.disconnect()
        return jsonify(ok=True, message="কনফিগ আপডেট হয়েছে", changed=changed)
    else:
        return jsonify(ok=False, message="কোনো ফিল্ড আপডেট করা হয়নি")


@app.route("/api/admin/config/reset", methods=["POST"])
@admin_required
def admin_config_reset():
    """Reset configuration to defaults"""
    from database import set_config
    defaults = Config.DEFAULTS.copy()
    for key, val in defaults.items():
        config.set(key, val)
    logger.info("[Config] Reset to defaults")
    # Apply hardware settings from reset defaults
    hw.mock = config.get_bool('hardware_mock')
    if not hw.mock:
        hw.port = config.get('arduino_port', '')
        hw.connect()
    else:
        if hw._connected:
            hw.disconnect()
    return jsonify(ok=True, message="ডিফল্টে রিসেট হয়েছে", config=config.to_dict())


@app.route("/admin")
@admin_required
def admin_dashboard():
    """এডমিন ড্যাশবোর্ড"""
    return render_template("admin.html")


@app.route("/api/hardware/ports")
def hw_ports():
    return jsonify(ports=hw.list_ports(), current=hw.port, mock=hw.is_mock)


@app.route("/api/hardware/test", methods=["POST"])
@admin_required
def hardware_test():
    """Test Arduino connection and manually trigger LED commands"""
    data = request.json or {}
    command = data.get("command", "test")
    port = data.get("port")

    result = {
        "success": False,
        "message": "",
        "current_port": hw.port,
        "is_mock": hw.is_mock,
    }

    try:
        # If port is specified, try to connect to it
        if port and port != hw.port:
            hw.port = port
            hw.connect()
            result["current_port"] = hw.port
            result["is_mock"] = hw.is_mock

        if hw.is_mock:
            result["success"] = True
            result["message"] = f"Mock mode: Command '{command}' would be sent to Arduino"
            # Send the command to see mock output
            if command != "test":
                if command == "set_login_success":
                    hw.set_login_success()
                elif command == "set_error":
                    hw.set_error()
                else:
                    hw.send(command)
        else:
            # Real hardware - send actual command
            if command == "connect":
                hw.connect()
                result["success"] = hw.is_connected
                result["message"] = f"Connected to {hw.port}" if hw.is_connected else "Connection failed"
            elif command == "set_login_success":
                success = hw.set_login_success()
                result["success"] = success
                result["message"] = "Sent login success pulse" if success else "Failed to send login pulse"
            elif command == "set_error":
                success = hw.set_error()
                result["success"] = success
                result["message"] = "Sent error flash" if success else "Failed to send error flash"
            elif command in hw.LED_COMMANDS:
                success = hw.send(command)
                result["success"] = success
                result["message"] = f"Sent '{command}' to Arduino" if success else "Failed to send command"
            else:
                result["message"] = f"Unknown command: {command}"

    except Exception as e:
        result["message"] = f"Error: {str(e)}"
        logger.error(f"[Hardware Test] {e}")

    return jsonify(result)


@app.route("/api/health")
def health_check():
    """Health check endpoint for monitoring/production"""
    try:
        # Test database connection
        conn = get_conn()
        conn.execute("SELECT 1").fetchone()
        conn.close()

        # Get system stats
        stats = {
            "status": "healthy",
            "timestamp": datetime.now().isoformat(),
            "database": "connected",
            "face_recognition": "active" if not face_engine.is_mock else "mock",
            "hardware": "real" if not hw.is_mock else "mock",
            "drivers_count": len(get_all_drivers()),
            "sessions_active": 1 if current_session.get("driver") else 0,
            "uptime_seconds": int(time.time() - app_start_time) if 'app_start_time' in globals() else 0
        }
        return jsonify(stats)
    except Exception as e:
        logger.error(f"[Health] Check failed: {e}")
        return jsonify(status="unhealthy", error=str(e)), 500


# ── Main ──────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="ট্রাক ড্রাইভার মনিটর")
    parser.add_argument("--port",  default=None,  help="Arduino COM পোর্ট (যেমন: COM3 বা /dev/ttyUSB0)")
    parser.add_argument("--mock",  action="store_true", help="হার্ডওয়্যার ছাড়া চালান")
    parser.add_argument("--host",  default="0.0.0.0")
    parser.add_argument("--flask-port", default=5000, type=int)
    args = parser.parse_args()

    # ডেটাবেজ প্রস্তুত করুন
    os.makedirs("data", exist_ok=True)
    init_db()

    # ড্রাইভারদের মুখ লোড করুন
    drivers = get_all_drivers()
    face_engine.load_known_faces(drivers)
    logger.info(f"[Startup] {len(drivers)} ড্রাইভার লোড | Face: {len(face_engine.loaded_drivers)} নিবন্ধিত")

    # Check admin password setup
    if not config.get('admin_password_hash'):
        logger.warning("[AdminAuth] No admin password set. Initialize with: POST /api/admin/setup")

    # Hardware configuration - database takes precedence, command-line can override at startup
    # Set port from command-line if provided, and persist to config
    if args.port:
        hw.port = args.port
        config.set('arduino_port', args.port)

    # If --mock flag is used, force mock mode in config (overrides any saved setting)
    if args.mock:
        config.set('hardware_mock', 1)

    # Now apply the configuration to hardware controller
    hw.mock = config.get_bool('hardware_mock')
    hw.connect()
    logger.info(f"[Startup] HW: {'Mock' if hw.is_mock else args.port} | Face AI: {'Mock' if face_engine.is_mock else 'Active'}")

    logger.info("=" * 55)
    logger.info("  ট্রাক ড্রাইভার মনিটরিং সিস্টেম চালু হয়েছে")
    logger.info(f"  ব্রাউজারে যান: http://localhost:{args.flask_port}")
    logger.info(f"  Hardware: {'সিমুলেশন (Mock)' if hw.is_mock else hw.port}")
    logger.info(f"  Face AI:  {'সিমুলেশন (Mock)' if face_engine.is_mock else 'সক্রিয় (OpenCV)'}")
    logger.info("=" * 55)

    app.run(host=args.host, port=args.flask_port, debug=False, threaded=True)


if __name__ == "__main__":
    main()
