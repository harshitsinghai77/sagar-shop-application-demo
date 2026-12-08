"""HTTP API route keys. Shared by the Lambda router, the local server and the CDK stack,
so a route only exists in one place."""

PUBLIC_ROUTES = frozenset({"GET /api/health"})
