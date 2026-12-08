#!/usr/bin/env python3
"""Root CLI shim: `python3 cli.py table|findings|metrics|check`."""
import sys

from gtm_join_kit.cli import main

if __name__ == "__main__":
    sys.exit(main())
