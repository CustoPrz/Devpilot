"""Write the API's OpenAPI document to a file without starting the server.

The web app generates its TypeScript types from this file, and CI regenerates them to
catch drift between the backend contract and the frontend.
"""

import json
import sys
from pathlib import Path

from devpilot.config import Settings
from devpilot.main import create_app

# The contract does not depend on configuration; the app is built but never started,
# so this URL is never connected to.
_UNUSED_DATABASE_URL = "postgresql+asyncpg://unused@localhost/unused"


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: devpilot-openapi <output.json>")
    document = create_app(Settings(database_url=_UNUSED_DATABASE_URL)).openapi()
    Path(sys.argv[1]).write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
