import os
import secrets

from flask import Flask, g, redirect, render_template, request, session, url_for

from server.auth import auth_bp
from server.database import init_db
from protocols.http_protocol import http_bp
from protocols.socket_protocol import socketio, start_metrics_broadcaster, disconnect_user

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_secret_key(instance_path):
    env_key = os.environ.get("SECRET_KEY")
    if env_key:
        return env_key

    key_file = os.path.join(instance_path, "secret_key")
    if os.path.exists(key_file):
        with open(key_file, "r", encoding="utf-8") as f:
            key = f.read().strip()
        if key:
            return key

    key = secrets.token_hex(32)
    with open(key_file, "w", encoding="utf-8") as f:
        f.write(key)
    return key


def create_app(test_config=None):
    app = Flask(
        __name__,
        instance_relative_config=True,
        template_folder=os.path.join(ROOT, "client", "templates"),
        static_folder=os.path.join(ROOT, "client", "static"),
    )
    os.makedirs(app.instance_path, exist_ok=True)

    app.config.from_mapping(
        SECRET_KEY=load_secret_key(app.instance_path),
        DATABASE=os.path.join(app.instance_path, 'flaskr.sqlite'),
    )

    if test_config is None:
        app.config.from_pyfile('config.py', silent=True)
    else:
        app.config.from_mapping(test_config)

    app.json.ensure_ascii = False

    init_db()
    app.register_blueprint(auth_bp)
    app.register_blueprint(http_bp)

    socketio.init_app(
        app,
        async_mode="threading",
        ping_interval=3,
        ping_timeout=5,
    )
    start_metrics_broadcaster()

    @app.before_request
    def remember_user_logging_out():
        if request.path == "/api/logout":
            g.logging_out_user_id = session.get("user_id")

    @app.after_request
    def disconnect_sockets_after_logout(response):
        user_id = g.pop("logging_out_user_id", None)
        if user_id is not None and response.status_code < 400:
            disconnect_user(user_id)
        return response

    @app.route('/')
    def home():
        return redirect(url_for('chat_page' if 'user_id' in session else 'login_page'))

    @app.route('/login')
    def login_page():
        return render_template('login.html')

    @app.route('/register')
    def register_page():
        return render_template('register.html')

    @app.route('/chat')
    def chat_page():
        if 'user_id' not in session:
            return redirect(url_for('login_page'))
        return render_template('chat.html')

    @app.route('/dashboard')
    def dashboard_page():
        return render_template('dashboard.html')

    return app