"""Create a Cognito user in a group (owner bootstrap and test accounts).

    python -m scripts.create_user <username> <owner|staff>

Generates a password that the admin sets. It is permanent, so the user never changes it.
The password is written to .cache/users/<username>.txt (git-ignored), never printed.
"""

import json
import secrets
import string
import sys
from pathlib import Path

import boto3

ROOT = Path(__file__).resolve().parent.parent
OUTPUTS = json.loads((ROOT / "infra" / "outputs.json").read_text())["gujrati-sweets-sagar-makronia"]


def temporary_password() -> str:
    alphabet = string.ascii_letters + string.digits
    while True:
        value = "".join(secrets.choice(alphabet) for _ in range(12))
        if any(c.isdigit() for c in value) and any(c.islower() for c in value):
            return value


def main(username: str, group: str) -> None:
    if group not in ("owner", "staff"):
        raise SystemExit("group must be owner or staff")
    cognito = boto3.client("cognito-idp", region_name="us-east-1")
    password = temporary_password()
    out = ROOT / ".cache" / "users" / f"{username}.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(password)
    cognito.admin_create_user(
        UserPoolId=OUTPUTS["UserPoolId"], Username=username, TemporaryPassword=password, MessageAction="SUPPRESS"
    )
    # The app has no change-password screen, so the password is permanent from the start.
    cognito.admin_set_user_password(UserPoolId=OUTPUTS["UserPoolId"], Username=username, Password=password, Permanent=True)
    cognito.admin_add_user_to_group(UserPoolId=OUTPUTS["UserPoolId"], Username=username, GroupName=group)
    print(f"created {username} in {group}; temporary password saved to {out.relative_to(ROOT)}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    main(sys.argv[1], sys.argv[2])
