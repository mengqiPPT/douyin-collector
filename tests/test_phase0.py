from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.db import REQUIRED_TABLES, ensure_demo_user, init_database, list_tables


class Phase0DatabaseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "journey.db"

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_initialization_creates_required_tables(self) -> None:
        init_database(self.db_path)
        self.assertTrue(REQUIRED_TABLES.issubset(list_tables(self.db_path)))

    def test_demo_user_is_idempotent(self) -> None:
        init_database(self.db_path)
        first = ensure_demo_user(self.db_path)
        second = ensure_demo_user(self.db_path)
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
