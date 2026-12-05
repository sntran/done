"""Build profiles must record the actual runtime and panic strategy."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ApeProfileTests(unittest.TestCase):
    def test_optimized_ape_records_panic_and_cross_crate_strategy(self):
        def plan(*extra):
            run = subprocess.run([sys.executable, str(ROOT / 'scripts/ape.py'), '--dry-run', *extra],
                                 text=True, capture_output=True, check=True)
            return json.loads(run.stdout)

        size = plan('--optimize')
        self.assertEqual((size['rust_lto'], size['rust_panic']), ('off', 'abort'))
        self.assertIn('profile.dev.panic="abort"', size['command'])
        self.assertIn('profile.dev.lto=false', size['command'])
        self.assertEqual(size['crypto_backend'], 'assembly')
        self.assertTrue(size['crypto_small'])
        self.assertNotIn('profile.dev.package.aws-lc-sys.opt-level=0', size['command'])
        portable = plan('--optimize', '--crypto-backend', 'portable')
        self.assertFalse(portable['crypto_small'])
        self.assertIn('profile.dev.package.aws-lc-sys.opt-level=0', portable['command'])
        self.assertEqual(size['cli_profile'], 'runtime')
        self.assertIn('done-runtime', size['command'][size['command'].index('--features') + 1])
        full = plan('--optimize', '--full-cli')
        self.assertEqual(full['cli_profile'], 'full')
        self.assertNotIn('done-runtime', full['command'][full['command'].index('--features') + 1])
        thin = plan('--optimize', '--lto', 'thin', '--panic', 'unwind')
        self.assertEqual((thin['rust_lto'], thin['rust_panic']), ('thin', 'unwind'))
        self.assertIn('profile.dev.lto="thin"', thin['command'])
        self.assertEqual((plan()['rust_lto'], plan()['rust_panic']), ('off', 'unwind'))
