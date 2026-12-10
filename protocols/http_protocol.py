from flask import Blueprint, jsonify, request, session

from server import database, groups, messaging, metrics

http_bp = Blueprint("http_protocol", __name__)


def _require_user():
    return session.get("user_id")


@http_bp.route("/api/messages", methods=["POST"])
def post_message():
    user_id = _require_user()
    if user_id is None:
        return jsonify({"success": False, "error": "Not authenticated"}), 401

    message, error = messaging.send_message(user_id, request.get_json(silent=True))
    if error:
        return jsonify({"success": False, "error": error}), 400
    return jsonify({"success": True, "message": message}), 201


@http_bp.route("/api/messages", methods=["GET"])
def poll_messages():
    user_id = _require_user()
    if user_id is None:
        return jsonify({"success": False, "error": "Not authenticated"}), 401

    metrics.http_client_seen(user_id)
    try:
        messages = messaging.get_missed(user_id, request.args.get("since", 0))
    except Exception:
        return jsonify({"success": False, "error": "Could not load messages"}), 500
    return jsonify({"success": True, "messages": messages})


@http_bp.route("/api/users", methods=["GET"])
def list_users():
    if _require_user() is None:
        return jsonify({"success": False, "error": "Not authenticated"}), 401
    return jsonify({"success": True, "users": database.get_users()})


@http_bp.route("/api/groups", methods=["POST"])
def create_group():
    user_id = _require_user()
    if user_id is None:
        return jsonify({"success": False, "error": "Not authenticated"}), 401

    group, error = groups.create_group(user_id, request.get_json(silent=True))
    if error:
        return jsonify({"success": False, "error": error}), 400
    return jsonify({"success": True, "group": group}), 201


@http_bp.route("/api/groups", methods=["GET"])
def list_groups():
    user_id = _require_user()
    if user_id is None:
        return jsonify({"success": False, "error": "Not authenticated"}), 401
    return jsonify({"success": True, "groups": groups.list_groups(user_id)})


@http_bp.route("/api/metrics", methods=["GET"])
def get_metrics():
    return jsonify(metrics.snapshot())