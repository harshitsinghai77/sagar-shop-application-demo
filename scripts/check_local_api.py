"""Assert-based check for the local harness. Run with:
    python -m scripts.check_local_api
Starts the local server on a free port, calls it over HTTP, then stops it.
"""

import json
import threading
import urllib.error
import urllib.request

from backend.app import lambda_handler
from scripts.local_server import build_server


def check_handler_directly() -> None:
    result = lambda_handler({"routeKey": "GET /health"}, None)
    assert result["statusCode"] == 200, result
    assert json.loads(result["body"]) == {"status": "ok"}, result

    missing = lambda_handler({"routeKey": "GET /nope"}, None)
    assert missing["statusCode"] == 404, missing
    print("ok: handler routes health and returns 404 for unknown routes")


def check_over_http() -> None:
    server = build_server(port=0)
    host, port = server.server_address[:2]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/health") as response:
            assert response.status == 200, response.status
            assert response.headers["content-type"] == "application/json"
            assert json.loads(response.read()) == {"status": "ok"}

        try:
            urllib.request.urlopen(f"http://{host}:{port}/missing")
        except urllib.error.HTTPError as error:
            assert error.code == 404, error.code
        else:
            raise AssertionError("expected 404 for unknown route")
    finally:
        server.shutdown()
        server.server_close()
    print("ok: local HTTP server returns health and 404 over real HTTP")


if __name__ == "__main__":
    check_handler_directly()
    check_over_http()
    print("all harness checks passed")
