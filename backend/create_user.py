"""
Create an Ephemeris user (kept for old notes; use backend.accounts).

    python -m backend.create_user <username> [analyst|supervisor|admin]

The password is prompted for (twice) and never taken from the command line, so it does not land in shell history
or process listings. Same rules as `python -m backend.accounts create`.
"""

import asyncio
import sys

from backend.accounts import _main


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        print("Usage: python -m backend.create_user <username> [analyst|supervisor|admin]")
        sys.exit(1)
    role = sys.argv[2] if len(sys.argv) == 3 else "analyst"
    sys.exit(asyncio.run(_main(["create", sys.argv[1], "--role", role])))
