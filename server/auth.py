import sqlite3
from werkzeug.security import generate_password_hash, check_password_hash
from server.database import get_connection
from flask import Blueprint, request, jsonify, session

auth_bp = Blueprint("auth", __name__)

def register_user(username, password):

    username = username.strip()

    if not username or not password:
        return False

    password_hash = generate_password_hash(password)

    conn = get_connection()

    try:
        conn.execute(
            "INSERT INTO users (username, password_hash) VALUES (?, ?)",
            (username, password_hash)
        )

        conn.commit()
        return True

    except sqlite3.IntegrityError:
        conn.rollback()
        return False

    finally:
        conn.close()

def authenticate_user(username, password):

    conn = get_connection()

    try:
        user = conn.execute(
            "SELECT * FROM users WHERE username = ?",
            (username.strip(),)
        ).fetchone()

        if user is None:
            return None

        if not check_password_hash(user["password_hash"], password):
            return None

        return {
            "user_id": user["user_id"],
            "username": user["username"]
        }

    finally:
        conn.close()

@auth_bp.route("/api/register", methods=["POST"])
def register():

    data = request.get_json(silent=True) or {}

    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "error": "Invalid input"
        }), 400

    username = data.get("username", "")
    password = data.get("password", "")

    if not isinstance(username, str) or not isinstance(password, str):
        return jsonify({"success": False, "error": "Invalid input"}), 400

    if not username.strip() or not password:
        return jsonify({"success": False, "error": "Missing credentials"}), 400

    if register_user(username, password):
        return jsonify({"success": True}), 201

    return jsonify({
        "success": False,
        "error": "Username already exists"
    }), 409

@auth_bp.route("/api/login", methods=["POST"])
def login():

    data = request.get_json(silent=True) or {}

    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "error": "Invalid input"
        }), 400

    username = data.get("username", "")
    password = data.get("password", "")

    if not isinstance(username, str) or not isinstance(password, str):
        return jsonify({"success": False, "error": "Invalid input"}), 400

    user = authenticate_user(username, password)

    if user is None:
        return jsonify({
            "success": False,
            "error": "Invalid username or password"
        }), 401

    session.clear()
    session["user_id"] = user["user_id"]
    session["username"] = user["username"]

    return jsonify({"success": True, "user": user})

@auth_bp.route("/api/logout", methods=["POST"])
def logout():

    session.clear()

    return jsonify({"success": True})

@auth_bp.route("/api/me", methods=["GET"])
def current_user():

    if "user_id" not in session:
        return jsonify({
            "success": False,
            "error": "Not authenticated"
        }), 401

    return jsonify({
        "success": True,
        "user": {
            "user_id": session["user_id"],
            "username": session["username"]
        }
    })