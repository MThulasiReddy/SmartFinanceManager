#!/usr/bin/env python
"""Create the initial Django superuser if no superuser exists yet.

Reads credentials from environment variables (ideal for Render deploys without shell access):
  - DJANGO_SUPERUSER_USERNAME (fallback: INITIAL_ADMIN_USERNAME)
  - DJANGO_SUPERUSER_PASSWORD (fallback: INITIAL_ADMIN_PASSWORD)
  - DJANGO_SUPERUSER_EMAIL    (fallback: INITIAL_ADMIN_EMAIL, optional)
  - DJANGO_SUPERUSER_FULL_NAME (fallback: INITIAL_ADMIN_FULL_NAME, optional)

Always exits cleanly (code 0) when a superuser already exists or credentials are not configured yet.
"""

import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402

django.setup()

from apps.accounts.superuser import ensure_initial_superuser  # noqa: E402


def main() -> int:
    result = ensure_initial_superuser()
    print(f"[superuser] {result.message}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
