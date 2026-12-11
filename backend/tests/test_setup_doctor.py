import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from harness.application.readiness import inspect_storage
from harness.core.config import Config
from harness.persistence.store import LocalStore


class SetupDoctorTests(unittest.TestCase):
    def test_cli_reports_missing_storage_then_existing_projection_without_starting_runtime(self):
        with tempfile.TemporaryDirectory(prefix='harness-doctor-', dir=Path.cwd()) as folder:
            root = Path(folder)
            env = {**os.environ, 'ASSISTANT_DATA_DIR': '.assistant', 'ASSISTANT_DATABASE_DIR': '',
                   'OPENAI_MODEL': 'gpt-6-luna', 'CONTAINER_MODE': 'false', 'HARNESS_ALLOWED_HOSTS': '',
                   'BROWSER_EXECUTABLE_PATH': str(root / 'missing-browser'),
                   'OPENAI_API_KEY': 'private-test-doctor-credential', 'HARNESS_TOKEN': 'private-test-doctor-token'}
            command = [sys.executable, '-m', 'harness.cli.setup_doctor', '--root', folder]
            result = subprocess.run(command, env=env, check=True, text=True, capture_output=True, timeout=10)
            first = json.loads(result.stdout)
            self.assertEqual(first['checks']['database']['status'], 'unavailable')
            self.assertEqual(first['checks']['workspace']['status'], 'unavailable')
            self.assertEqual(first['checks']['browser']['status'], 'unavailable')
            self.assertFalse((root / '.assistant').exists())
            self.assertNotIn('private-test-doctor', result.stdout)

            directory = root / '.assistant'
            (directory / 'workspace').mkdir(parents=True)
            store = LocalStore(directory / 'assistant.sqlite')
            try:
                store.set_setting('memoryProjectionStale', True)
                result = subprocess.run(command, env=env, check=True, text=True, capture_output=True, timeout=10)
                checks = json.loads(result.stdout)['checks']
                self.assertEqual(checks['database']['status'], 'ready')
                self.assertEqual(checks['workspace']['status'], 'ready')
                self.assertEqual(checks['projection']['status'], 'degraded')
                self.assertEqual(checks['model']['status'], 'unverified')
                self.assertFalse(store.list_events())
                self.assertFalse(store.list_schedules())
                self.assertFalse(store.list_usage())
                self.assertNotIn('private-test-doctor', result.stdout)
                self.assertNotIn(folder, result.stdout)
            finally:
                store.close()

    def test_readonly_database_and_unwritable_workspace_have_recovery_guidance(self):
        with tempfile.TemporaryDirectory(prefix='harness-doctor-', dir=Path.cwd()) as folder:
            root = Path(folder)
            store = LocalStore(root / 'assistant.sqlite')
            store.close()
            (root / 'workspace').write_text('This is a file, not a workspace directory.', encoding='utf-8')
            connection = sqlite3.connect((root / 'assistant.sqlite').as_uri() + '?mode=ro', uri=True)
            with patch('harness.application.readiness.sqlite3.connect', return_value=connection):
                checks = inspect_storage(Config(root=root, data_dir=root))
            for name in ('database', 'workspace'):
                self.assertEqual(checks[name]['status'], 'unavailable')
                self.assertTrue(checks[name]['recovery'])
