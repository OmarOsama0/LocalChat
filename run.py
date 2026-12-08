from server.app import create_app
from protocols.socket_protocol import socketio

app = create_app()

if __name__ == "__main__":
    socketio.run(
        app,
        host="0.0.0.0",
        port=5000,
        debug=False,
        use_reloader=False,           # the reloader would start everything twice
        allow_unsafe_werkzeug=True,
    )