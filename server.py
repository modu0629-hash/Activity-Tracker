import os
from datetime import datetime, timedelta
from functools import wraps

from flask import Flask, render_template, jsonify, request, session, redirect, url_for
from flask_socketio import SocketIO, disconnect
from werkzeug.security import check_password_hash

import db

app = Flask(__name__)
app.config["DEBUG"] = False
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=365)
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

# Will be configured by main.py via init_app_security()
socketio = None

# Will be set by main.py
tracker_ref = None


def init_app_security(config):
    """Initialize Flask secret key, CORS, and SocketIO from config."""
    global socketio
    app.config["SECRET_KEY"] = config["dashboard"]["secret_key"]
    allowed_origins = ["http://localhost:5555", "http://127.0.0.1:5555"]
    socketio = SocketIO(app, cors_allowed_origins=allowed_origins, async_mode="eventlet")

    # Register SocketIO auth check
    @socketio.on("connect")
    def handle_connect():
        if not session.get("authenticated"):
            disconnect()

    return socketio


# --- Helpers ---

def safe_int(value, default, min_val, max_val):
    """Parse an integer parameter with bounds."""
    try:
        v = int(value)
        return max(min_val, min(v, max_val))
    except (TypeError, ValueError):
        return default


def _check_auto_login_token():
    """URL의 token 파라미터로 자동 로그인 처리."""
    token = request.args.get("token")
    if token:
        from config import load_config
        config = load_config()
        valid_token = config.get("dashboard", {}).get("auto_login_token", "")
        if valid_token and token == valid_token:
            session["authenticated"] = True
            session.permanent = True
            return True
    return False


def login_required(f):
    """Decorator: redirect to login page if not authenticated."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("authenticated"):
            _check_auto_login_token()
        if not session.get("authenticated"):
            if request.path.startswith("/api/"):
                return jsonify({"error": "Unauthorized"}), 401
            return redirect(url_for("login_page"))
        return f(*args, **kwargs)
    return decorated


# --- Security headers ---

@app.after_request
def add_security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' https://cdnjs.cloudflare.com; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; "
        "connect-src 'self' ws: wss:; "
        "img-src 'self' data:;"
    )
    return response


# --- Auth routes ---

@app.route("/login", methods=["GET"])
def login_page():
    if session.get("authenticated"):
        return redirect(url_for("index"))
    return render_template("login.html")


@app.route("/login", methods=["POST"])
def login_submit():
    from config import load_config
    password = request.form.get("password", "")
    config = load_config()
    hashed = config["dashboard"].get("password", "")

    if hashed and check_password_hash(hashed, password):
        session["authenticated"] = True
        session.permanent = True
        return redirect(url_for("index"))

    return render_template("login.html", error=True)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login_page"))


# --- Main routes ---

@app.route("/")
@login_required
def index():
    return render_template("index.html")


@app.route("/api/status")
@login_required
def api_status():
    """Current status: active app, session info."""
    data = {
        "current_app": None,
        "current_title": None,
        "session": db.get_current_session(),
        "uptime": None,
    }
    if tracker_ref:
        data["current_app"] = tracker_ref.current_app
        data["current_title"] = tracker_ref.current_title

    sess = data["session"]
    if sess and sess.get("login_time"):
        login_dt = datetime.fromisoformat(sess["login_time"])
        elapsed = (datetime.now() - login_dt).total_seconds()
        data["uptime"] = int(elapsed)

    # Include tunnel URL if available
    try:
        from tunnel import get_tunnel_url
        data["tunnel_url"] = get_tunnel_url()
    except Exception:
        data["tunnel_url"] = None

    return jsonify(data)


@app.route("/api/apps")
@login_required
def api_apps():
    """App usage summary."""
    days = safe_int(request.args.get("days"), 1, 1, 365)
    return jsonify({
        "summary": db.get_app_summary(days),
        "detail": db.get_app_usage(days),
    })


@app.route("/api/searches")
@login_required
def api_searches():
    days = safe_int(request.args.get("days"), 1, 1, 365)
    return jsonify(db.get_searches(days))


@app.route("/api/history")
@login_required
def api_history():
    days = safe_int(request.args.get("days"), 1, 1, 365)
    limit = safe_int(request.args.get("limit"), 200, 1, 500)
    return jsonify(db.get_browser_history(days, limit))


@app.route("/api/sessions")
@login_required
def api_sessions():
    days = safe_int(request.args.get("days"), 7, 1, 365)
    return jsonify(db.get_sessions(days))


@app.route("/api/browsers")
@login_required
def api_browsers():
    """List detected browsers."""
    from monitors import detect_browsers
    browsers = detect_browsers()
    return jsonify({name: os.path.exists(path) for name, path in browsers.items()})


def emit_realtime_update(data):
    """Push real-time update to all connected clients."""
    if socketio:
        socketio.emit("activity_update", data)


def run_server(host="127.0.0.1", port=5555):
    if socketio:
        socketio.run(app, host=host, port=port, log_output=False)
