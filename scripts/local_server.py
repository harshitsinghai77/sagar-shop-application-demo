"""Local HTTP server that passes requests to backend.app.lambda_handler.

Requests are converted to the HTTP API (payload format 2.0) event shape, so the
same handler runs locally and on Lambda. Run with:
    python -m scripts.local_server

LOCAL ONLY: the bearer token payload is decoded without signature checks and passed
as JWT claims. Without a token a dev user is used (set LOCAL_AUTH=cognito to require tokens).
On AWS the HTTP API JWT authorizer verifies the token before Lambda runs.
"""

import base64
import json
import logging
import os
import re
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qsl

import boto3

LOCAL_DYNAMODB = "http://127.0.0.1:8001"  # docker-compose.yml
# Local DynamoDB by default, so local runs and every script that imports this module never touch the shop's tables.
# ALLOW_PROD=1 uses the real tables with your AWS profile (only for deliberate prod scripts such as clean_test_data).
USE_PROD = os.environ.get("ALLOW_PROD") == "1"
if not USE_PROD:
    os.environ["AWS_ENDPOINT_URL_DYNAMODB"] = LOCAL_DYNAMODB
    os.environ.pop("AWS_PROFILE", None)  # dummy keys below win; real credentials are never needed or sent locally
    os.environ["AWS_ACCESS_KEY_ID"] = "local"
    os.environ["AWS_SECRET_ACCESS_KEY"] = "local"
    os.environ.pop("AWS_SESSION_TOKEN", None)
boto3.setup_default_session(region_name="us-east-1")
for _env, _name in {
    "ITEMS_TABLE": "items",
    "VENDORS_TABLE": "vendors",
    "PURCHASES_TABLE": "purchases",
    "BATCHES_TABLE": "batches",
    "SALES_TABLE": "sales",
    "WASTE_TABLE": "wastage",
    "AUDIT_TABLE": "audit",
    "COMPLAINTS_TABLE": "complaints",
}.items():
    os.environ.setdefault(_env, f"gujarati-sweets-{_name}")

from backend.app import ROUTES, lambda_handler  # noqa: E402
from backend.routes import PUBLIC_ROUTES  # noqa: E402
from backend.web import json_response  # noqa: E402

logger = logging.getLogger(__name__)

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
MAX_BODY_BYTES = 1024 * 1024
# shortcut: one thread per connection with a socket timeout, fine for one developer, upgrade to a bounded worker pool if load tests ever run against it.


def _template_regex(route_key: str) -> re.Pattern[str]:
    method, path = route_key.split(" ", 1)
    pattern = re.sub(r"\\\{(\w+)\\\}", r"(?P<\1>[^/]+)", re.escape(path))
    return re.compile(f"^{method} {pattern}$")


ROUTE_PATTERNS = [(key, _template_regex(key)) for key in ROUTES]


def match_route(method: str, path: str) -> tuple[str, dict[str, str]]:
    for key, pattern in ROUTE_PATTERNS:
        found = pattern.match(f"{method} {path}")
        if found:
            return key, found.groupdict()
    return f"{method} {path}", {}


def unverified_claims(headers: dict[str, str]) -> dict[str, Any] | None:
    auth = headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        return None
    try:
        payload = auth.split(" ", 1)[1].split(".")[1]
        return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (IndexError, ValueError):
        return None


def build_event(method: str, raw_path: str, headers: dict[str, str], body: str) -> dict[str, Any]:
    path, _, query = raw_path.partition("?")
    headers = {key.lower(): value for key, value in headers.items()}
    route_key, params = match_route(method, path)
    request_context: dict[str, Any] = {"http": {"method": method, "path": path}}
    claims = unverified_claims(headers)
    if not claims and os.environ.get("LOCAL_AUTH") != "cognito":
        # Local dev identity while sign-in is parked. X-Dev-Role switches between owner and staff.
        role = "staff" if headers.get("x-dev-role") == "staff" else "owner"
        claims = {"username": f"dev-{role}", "cognito:groups": [role]}
    if claims:
        request_context["authorizer"] = {"jwt": {"claims": claims}}
    # Repeated keys are joined by commas, as API Gateway payload 2.0 does. The key is omitted when there is no query.
    query_params: dict[str, str] = {}
    for key, value in parse_qsl(query, keep_blank_values=True):
        query_params[key] = f"{query_params[key]},{value}" if key in query_params else value
    event: dict[str, Any] = {
        "version": "2.0",
        "routeKey": route_key,
        "rawPath": path,
        "rawQueryString": query,
        "headers": headers,
        "pathParameters": params or None,
        "body": body or None,
        "isBase64Encoded": False,
        "requestContext": request_context,
        "_needs_auth": route_key in ROUTES and route_key not in PUBLIC_ROUTES,
        "_has_claims": bool(claims),
    }
    if query_params:
        event["queryStringParameters"] = query_params
    return event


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
        # Mirror the JWT authorizer: protected routes without a token get 401 before the handler.
        if event.pop("_needs_auth") and not event.pop("_has_claims"):
            self._send(json_response(HTTPStatus.UNAUTHORIZED, {"message": "Unauthorized"}))
            return
        event.pop("_has_claims", None)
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
    if USE_PROD:
        logger.warning("DynamoDB: PRODUCTION tables (ALLOW_PROD=1)")
    else:
        logger.info("DynamoDB: local at %s", LOCAL_DYNAMODB)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logger.info("Stopping local API")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
