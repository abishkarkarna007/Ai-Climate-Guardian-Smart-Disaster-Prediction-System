"""Development entry point: python run.py"""
import os
import socket
import sys

from app import create_app, start_scanner

app = create_app()


def port_in_use(host: str, port: int) -> bool:
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex(("127.0.0.1" if host == "0.0.0.0" else host, port)) == 0


if __name__ == "__main__":
    debug = os.getenv("FLASK_DEBUG", "0") == "1"
    host, port = os.getenv("HOST", "127.0.0.1"), int(os.getenv("PORT", "5000"))
    reloaded = os.environ.get("WERKZEUG_RUN_MAIN") == "true"
    # Windows lets a second copy share the port, and the older one keeps answering.
    if not reloaded and port_in_use(host, port):
        sys.exit(f"Port {port} is already in use: the app is probably still running in another "
                 "terminal. Stop that copy first, then start it again.")
    # With the reloader, start the scanner only in the serving process.
    if not debug or reloaded:
        start_scanner(app)
    app.run(host=host, port=port, debug=debug)
