import json
import tempfile
import unittest
from pathlib import Path

import backup


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        backup.config_dir = self.root / 'config'
        backup.setup_file = backup.config_dir / 'setup.json'
        backup.old_setup_file = backup.config_dir / 'old_setup.json'
        backup.log_file = backup.config_dir / 'backup.log'
        backup.stop_file = backup.config_dir / 'stop.request'

    def tearDown(self):
        self.tmp.cleanup()

    def test_append_log_creates_file(self):
        backup.append_log('test started')
        self.assertTrue(backup.log_file.exists())
        self.assertIn('test started', backup.log_file.read_text(encoding='utf-8'))

    def test_checks_rejects_missing_source(self):
        self.assertFalse(backup.checks(self.root / 'missing', self.root / 'destination'))

    def test_checks_rejects_source_as_destination(self):
        self.assertFalse(backup.checks(self.root, self.root))

    def test_copy_backup_copies_file(self):
        source = self.root / 'source'
        destination = self.root / 'destination'
        source.mkdir()
        (source / 'file.txt').write_text('test', encoding='utf-8')
        self.assertTrue(backup.copy_backup(source, destination))
        self.assertEqual((destination / 'file.txt').read_text(encoding='utf-8'), 'test')

    def test_load_setup_rejects_invalid_backup_done(self):
        backup.config_dir.mkdir(parents=True)
        data = {
            'key': '1' * 50,
            'source_path': str(self.root),
            'destination_path': str(self.root / 'destination'),
            'destination_relative_path': 'destination',
            'date': '2026-12-23',
            'backup_done': 'yes',
        }
        backup.setup_file.write_text(json.dumps(data), encoding='utf-8')
        with self.assertRaises(ValueError):
            backup.load_setup()

    def test_load_setup_rejects_invalid_relative_destination(self):
        backup.config_dir.mkdir(parents=True)
        data = {
            'key': '1' * 50,
            'source_path': str(self.root),
            'destination_path': str(self.root / 'destination'),
            'destination_relative_path': '../outside',
            'date': '2026-12-23',
            'backup_done': False,
        }
        backup.setup_file.write_text(json.dumps(data), encoding='utf-8')
        with self.assertRaises(ValueError):
            backup.load_setup()


if __name__ == '__main__':
    unittest.main()
