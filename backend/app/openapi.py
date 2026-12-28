"""Prints the description of our API. The web app makes its TypeScript types from it.

uv run python -m app.openapi > openapi.json
"""

import json

from app.main import app

if __name__ == "__main__":
    print(json.dumps(app.openapi(), indent=2))
