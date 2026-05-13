"""Shared pytest config: ensures tests/ is on sys.path so they can import simulators."""

import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
