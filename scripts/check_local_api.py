"""Assert-based check for the local harness. Run with:
    python -m scripts.check_local_api
Starts the local server on a free port, calls it over HTTP, then stops it.
Plain checks are used instead of assert statements so they still run under python -O.
"""

import json
import logging
import threading
import urllib.error
import urllib.request

from backend.app import lambda_handler
from scripts.local_server import build_server

logger = logging.getLogger(__name__)
REQUEST_TIMEOUT_SECONDS = 5


def expect(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def check_handler_directly() -> None:
    result = lambda_handler({"routeKey": "GET /health"}, None)
    expect(result["statusCode"] == 200, f"health status was {result['statusCode']}")
    expect(json.loads(result["body"]) == {"status": "ok"}, f"health body was {result['body']}")

    missing = lambda_handler({"routeKey": "GET /nope"}, None)
    expect(missing["statusCode"] == 404, f"unknown route status was {missing['statusCode']}")
    logger.info("ok: handler routes health and returns 404 for unknown routes")


def check_over_http() -> None:
    server = build_server(port=0)
    host, port = server.server_address[:2]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/health", timeout=REQUEST_TIMEOUT_SECONDS) as response:
            expect(response.status == 200, f"health over HTTP was {response.status}")
            expect(response.headers["content-type"] == "application/json", "health content-type was wrong")
            expect(json.loads(response.read()) == {"status": "ok"}, "health body over HTTP was wrong")

        try:
            urllib.request.urlopen(f"http://{host}:{port}/missing", timeout=REQUEST_TIMEOUT_SECONDS)
        except urllib.error.HTTPError as error:
            expect(error.code == 404, f"unknown route over HTTP was {error.code}")
        else:
            raise AssertionError("expected 404 for unknown route over HTTP")
    finally:
        server.shutdown()
        server.server_close()
    logger.info("ok: local HTTP server returns health and 404 over real HTTP")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    check_handler_directly()
    check_over_http()
    logger.info("all harness checks passed")


if __name__ == "__main__":
    main()
