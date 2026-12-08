import os

from flask import Flask, redirect, render_template, session, url_for

from server.auth import auth_bp
from server.database import init_db
from protocols.http_protocol import http_bp
from protocols.socket_protocol import socketio, start_metrics_broadcaster

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def create_app(test_config=None):
    app = Flask(
        __name__,
        instance_relative_config=True,
        template_folder=os.path.join(ROOT, "client", "templates"),
        static_folder=os.path.join(ROOT, "client", "static"),
    )
    app.config.from_mapping(
    SECRET_KEY=os.environ.get(
        "SECRET_KEY",
        "localchat-development-only"
    ),
    DATABASE=os.path.join(app.instance_path, 'flaskr.sqlite'),
)

    if test_config is None:
        app.config.from_pyfile('config.py', silent=True)
    else:
        app.config.from_mapping(test_config)

    os.makedirs(app.instance_path, exist_ok=True)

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