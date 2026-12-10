"""Throwaway check for the local harness: python -m scripts.check_local_api"""

import base64
import json
import threading
import urllib.error
import urllib.request

from scripts.local_server import build_server, match_route


def fake_token(claims: dict) -> str:
    payload = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    return f"x.{payload}.x"


def call(base: str, path: str, token: str | None = None) -> tuple[int, dict]:
    request = urllib.request.Request(base + path, headers={"Authorization": f"Bearer {token}"} if token else {})
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"{}")


server = build_server(port=0)
host, port = server.server_address[:2]
threading.Thread(target=server.serve_forever, daemon=True).start()
base = f"http://{host}:{port}"
try:
    assert call(base, "/api/health") == (200, {"status": "ok"})
    assert call(base, "/api/me")[0] == 401
    owner = fake_token({"username": "sagar", "cognito:groups": ["owner"]})
    assert call(base, "/api/me", owner) == (200, {"username": "sagar", "groups": ["owner"], "role": "owner"})
    staff = fake_token({"username": "ravi", "cognito:groups": "[staff]"})
    assert call(base, "/api/me", staff)[1]["role"] == "staff"
    assert call(base, "/api/nope")[0] == 404
finally:
    server.shutdown()
    server.server_close()

assert match_route("GET", "/api/x/abc") == ("GET /api/x/abc", {})
print("harness checks passed")
