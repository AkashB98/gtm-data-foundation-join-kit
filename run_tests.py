#!/usr/bin/env python3
"""Run the test suite: `python3 run_tests.py`
(equivalent to `python3 -m unittest discover -s tests -v`;
the tests are unittest-style, so `python3 -m pytest tests` also
runs them wherever pytest is installed)."""
import sys
import unittest
from pathlib import Path

if __name__ == "__main__":
    suite = unittest.TestLoader().discover(
        str(Path(__file__).parent / "tests"))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)
