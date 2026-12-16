"""AWS Lambda entry point for the API: API Gateway (HTTP API) -> Mangum -> FastAPI.

CloudFront serves the web app and forwards /api/* to API Gateway unchanged, so the browser
sees one origin (the refresh cookie is SameSite=Strict and never needs CORS). Mangum strips
the /api prefix, so the routes are the same ones uvicorn serves locally.
"""

from app.aws_secrets import load_secrets_into_env

# Secrets first: settings are read (and cached) when the app modules below are imported.
load_secrets_into_env()

from mangum import Mangum  # noqa: E402

from app.main import app  # noqa: E402

# lifespan="off": the app has no startup/shutdown hooks, and skipping them saves cold-start time.
handler = Mangum(app, lifespan="off", api_gateway_base_path="/api")
