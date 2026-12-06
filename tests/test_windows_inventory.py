"""Windows diagnostics must include every linked provider, without duplicates."""
import copy
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which('powershell.exe') and shutil.which('wslpath'), 'requires native Windows PowerShell through WSL')
class WindowsInventoryTests(unittest.TestCase):
    def test_receipt_controls_required_providers_and_rejects_bad_inventories(self):
        with tempfile.TemporaryDirectory(dir=ROOT / 'build', prefix='inventory-test-') as directory:
            work = Path(directory)
            native = lambda path: subprocess.check_output(['wslpath', '-w', str(path)], text=True).strip()
            quote = lambda text: "'" + text.replace("'", "''") + "'"
            script = (ROOT / 'scripts/verify_windows_abi.ps1').read_text()
            command = ('& {' + script + '} -Bundle ' + quote(native(work)) +
                       ' -Report ' + quote(native(work / 'report.json')) + ' -InventoryOnly')
            names = ['statfs-musl-buffer-boundary', 'socket-constants-errors-ipv4-ipv6',
                     'rust-error-strings', 'rust-thread-contention']
            cases = [dict(name=name, program='fixture.com', arguments=[], sha256='0' * 64,
                          field='passed', expected=True) for name in names]
            providers = []
            for version in ['0_40_0', '0_46_0']:
                name = 'aws_lc_' + version + '-crypto-probe'
                providers.append(dict(artifact='/checked/source/' + name + '.com',
                                      artifact_sha256='1' * 64, passed=True))
                cases.append(dict(name=name, program=name + '.com', arguments=[], sha256='1' * 64,
                                  field='passed', expected=True))
            (work / 'linux-result.json').write_text(json.dumps(dict(crypto_probe=dict(passed=True, results=providers))))

            def invoke(rows, expected):
                (work / 'abi-cases.json').write_text(json.dumps(rows))
                run = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', command],
                                     cwd='/mnt/c/WINDOWS', text=True, capture_output=True, timeout=30)
                self.assertEqual(run.returncode, 0 if expected else 1, run.stdout + run.stderr)
                report = json.loads((work / 'report.json').read_text(encoding='utf-8-sig'))
                self.assertEqual(report['passed'], expected)

            invoke(cases, True)
            invoke(cases[:-1], False)
            invoke(cases[1:], False)  # Missing the statfs boundary probe is a failure.
            duplicate = copy.deepcopy(cases)
            duplicate[-1] = duplicate[-2]
            invoke(duplicate, False)
            stale = copy.deepcopy(cases)
            stale[-1]['sha256'] = '2' * 64
            invoke(stale, False)


if __name__ == '__main__':
    unittest.main()
