"""Create the app's tables in local DynamoDB (docker compose up -d first). Skips tables that exist.

    python -m scripts.create_local_tables
"""

import logging
import os
import sys

import boto3

import scripts.local_server as local  # sets the local endpoint and table names
from backend.db import TABLE_ENV

logger = logging.getLogger(__name__)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if local.USE_PROD:
        sys.exit("Refusing: ALLOW_PROD=1 is set. Production tables are created by CDK.")
    client = boto3.client("dynamodb")
    existing = set(client.list_tables()["TableNames"])
    for kind, env_name in TABLE_ENV.items():
        name = os.environ[env_name]
        if name in existing:
            logger.info("exists   %s", name)
            continue
        keys = [("pk", "HASH"), ("sk", "RANGE")] if kind == "AUDIT" else [("id", "HASH")]
        client.create_table(
            TableName=name,
            BillingMode="PAY_PER_REQUEST",
            KeySchema=[{"AttributeName": key, "KeyType": key_type} for key, key_type in keys],
            AttributeDefinitions=[{"AttributeName": key, "AttributeType": "S"} for key, _ in keys],
        )
        logger.info("created  %s", name)


if __name__ == "__main__":
    main()
