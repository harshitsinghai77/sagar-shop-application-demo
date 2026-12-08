"""Local HTTP server that passes requests to backend.app.lambda_handler.

Requests are converted to the HTTP API (payload format 2.0) event shape, so the
same handler runs locally and on Lambda. Run with:
    python -m scripts.local_server
"""

import logging
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from backend.app import json_response, lambda_handler

logger = logging.getLogger(__name__)

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
MAX_BODY_BYTES = 1024 * 1024
# shortcut: one thread per connection with a socket timeout, fine for one developer, upgrade to a bounded worker pool if load tests ever run against it.


def build_event(method: str, raw_path: str, headers: dict[str, str], body: str) -> dict[str, Any]:
    path, _, query = raw_path.partition("?")
    return {
        "version": "2.0",
        "routeKey": f"{method} {path}",
        "rawPath": path,
        "rawQueryString": query,
        "headers": {key.lower(): value for key, value in headers.items()},
        "body": body or None,
        "isBase64Encoded": False,
        "requestContext": {"http": {"method": method, "path": path}},
    }


class LocalRequestHandler(BaseHTTPRequestHandler):
    timeout = 10

    def _dispatch(self) -> None:
        try:
            length = int(self.headers.get("content-length") or 0)
        except ValueError:
            self._send(json_response(HTTPStatus.BAD_REQUEST, {"error": "invalid content-length"}))
            return
        if not 0 <= length <= MAX_BODY_BYTES:
            self._send(json_response(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "body too large"}))
            return
        raw = self.rfile.read(length) if length else b""
        try:
            body = raw.decode("utf-8")
        except UnicodeDecodeError:
            self._send(json_response(HTTPStatus.BAD_REQUEST, {"error": "body must be utf-8"}))
            return
        event = build_event(self.command, self.path, dict(self.headers), body)
        self._send(lambda_handler(event, None))

    def _send(self, result: dict[str, Any]) -> None:
        payload = (result.get("body") or "").encode("utf-8")
        self.send_response(int(result["statusCode"]))
        for name, value in result.get("headers", {}).items():
            self.send_header(name, value)
        self.send_header("content-length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    do_GET = _dispatch
    do_POST = _dispatch
    do_PUT = _dispatch
    do_DELETE = _dispatch

    def log_message(self, format: str, *args: Any) -> None:
        logger.info("%s %s", self.address_string(), format % args)


def build_server(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), LocalRequestHandler)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    server = build_server()
    logger.info("Local API on http://%s:%d", *server.server_address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logger.info("Stopping local API")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
