"""Local HTTP server that passes requests to backend.app.lambda_handler.

Requests are converted to the HTTP API (payload format 2.0) event shape, so the
same handler runs locally and on Lambda. Run with:
    python -m scripts.local_server
"""

import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from backend.app import lambda_handler

logger = logging.getLogger(__name__)

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000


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
    def _dispatch(self) -> None:
        length = int(self.headers.get("content-length", "0"))
        body = self.rfile.read(length).decode("utf-8") if length else ""
        event = build_event(self.command, self.path, dict(self.headers), body)
        result = lambda_handler(event, None)
        payload = str(result.get("body", "")).encode("utf-8")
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
