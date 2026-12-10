"""Route keys that skip JWT auth (the CDK stack reads this). Every other route is declared once,
in ROUTES in backend/app.py, and needs a valid token."""

PUBLIC_ROUTES = frozenset({"GET /api/health"})
