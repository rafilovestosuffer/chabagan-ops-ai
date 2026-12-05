"""Test isolation: every test session uses its own throw-away SQLite file. This runs before any test module imports
the app, so no test can ever read, reset or race with the real store (backend/data/platform.db) or a running worker."""

import os
import tempfile
from pathlib import Path

os.environ["CHA_DB_PATH"] = str(Path(tempfile.mkdtemp(prefix="cha-tests-")) / "test.db")
os.environ.pop("CHA_PROCESSING", None)  # inline unless a test sets worker mode itself
os.environ["CHA_RETRIEVAL"] = "off"  # no live embedding calls; tests/test_retrieval.py switches it on with a fake
