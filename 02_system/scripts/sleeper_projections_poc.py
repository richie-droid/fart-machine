"""Backward-compatible CLI for the Sleeper scoring diagnostic."""

from __future__ import annotations

import sys

from sleeper_projection_core import main


if __name__ == "__main__":
    sys.exit(main())
