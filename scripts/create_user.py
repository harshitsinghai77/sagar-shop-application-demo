"""Create a Cognito user in a group (owner bootstrap and test accounts).

    python -m scripts.create_user <username> <owner|staff>

Generates a temporary password. The user sets their own password at first sign-in.
The temporary password is written to .cache/users/<username>.txt (git-ignored), never printed.
"""

import json
import secrets
import string
import sys
from pathlib import Path

import boto3

ROOT = Path(__file__).resolve().parent.parent
OUTPUTS = json.loads((ROOT / "infra" / "outputs.json").read_text())["GujaratiSweets"]


def temporary_password() -> str:
    alphabet = string.ascii_letters + string.digits
    while True:
        value = "".join(secrets.choice(alphabet) for _ in range(12))
        if any(c.isdigit() for c in value) and any(c.islower() for c in value):
            return value


def main(username: str, group: str) -> None:
    if group not in ("owner", "staff"):
        raise SystemExit("group must be owner or staff")
    cognito = boto3.Session(profile_name="personal-dev", region_name="us-east-1").client("cognito-idp")
    password = temporary_password()
    out = ROOT / ".cache" / "users" / f"{username}.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(password)
    cognito.admin_create_user(
        UserPoolId=OUTPUTS["UserPoolId"], Username=username, TemporaryPassword=password, MessageAction="SUPPRESS"
    )
    cognito.admin_add_user_to_group(UserPoolId=OUTPUTS["UserPoolId"], Username=username, GroupName=group)
    print(f"created {username} in {group}; temporary password saved to {out.relative_to(ROOT)}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    main(sys.argv[1], sys.argv[2])
