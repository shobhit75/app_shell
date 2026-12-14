"""Apply repository PostgreSQL migrations with a privileged URL."""
from __future__ import annotations

import os
import sys

from engine.migrations import apply_migrations


def main() -> int:
    url = os.environ.get("APP_DATABASE_MIGRATION_URL", "")
    if not url:
        print("APP_DATABASE_MIGRATION_URL is required (privileged migration role).", file=sys.stderr)
        return 2
    applied = apply_migrations(url)
    print("Applied: " + ", ".join(applied) if applied else "Database schema is already up to date.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
