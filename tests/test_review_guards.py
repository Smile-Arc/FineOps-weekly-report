"""Local snapshots and installer guardrails. No setup or uninstall process is run."""
import ast
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'tools'
SCRIPTS = ('analyze_jobs', 'analyze_metrics', 'analyze_ts', 'extract_values', 'fs_usage')


class OfflineToolTests(unittest.TestCase):
    def test_snapshot_analyzers_have_no_network_dependencies(self):
        for name in SCRIPTS:
            with self.subTest(name=name):
                text = (TOOLS / (name + '.py')).read_text(encoding='utf-8-sig')
                self.assertFalse('ops_' + 'sign_key' in text.lower())
                imports = {alias.name for node in ast.walk(ast.parse(text))
                           if isinstance(node, (ast.Import, ast.ImportFrom)) for alias in node.names}
                self.assertFalse(imports - {'re', 'sys', 'collections', 'datetime'})

    def test_offline_tools_read_synthetic_utf8_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            snapshot = Path(tmp) / '合成快照.txt'
            snapshot.write_text(''.join(
                f'node_filesystem_{metric}_bytes{{job="synthetic",instance="demo",mountpoint="/",device="disk"}} {v} 1796500000000\n'
                for metric, v in [('avail', 35), ('size', 100)]), encoding='utf-8-sig')
            for name, expected in zip(SCRIPTS, ['synthetic', 'synthetic', 'synthetic', 'demo', '65.00']):
                with self.subTest(name=name):
                    result = subprocess.run([sys.executable, '-I', '-X', 'utf8', str(TOOLS / (name + '.py')), str(snapshot)],
                                            capture_output=True, encoding='utf-8', timeout=15)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn(expected, result.stdout)


    def test_timestamp_summary_rejects_empty_input_and_counts_distinct_times(self):
        with tempfile.TemporaryDirectory() as tmp:
            snapshot = Path(tmp) / 'sample.txt'
            command = [sys.executable, '-I', '-X', 'utf8', str(TOOLS / 'analyze_ts.py'), str(snapshot)]
            snapshot.write_text('# empty', encoding='utf-8')
            result = subprocess.run(command, capture_output=True, encoding='utf-8', timeout=15)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('没有带毫秒时间戳的有效样本', result.stderr)
            snapshot.write_text('metric{job="demo"} 0 1796500000000\nmetric{job="demo"} 1 1796500060000\n', encoding='utf-8')
            result = subprocess.run(command, capture_output=True, encoding='utf-8', timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('1 个包含多个时间点', result.stdout)


class PackagingTests(unittest.TestCase):
    def test_packaging_rejects_partial_stale_and_failed_runs(self):
        import os
        from tools.package_release import verified_test_count
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            case = folder / 'test_sample.py'
            case.write_text('class Sample:\n    def test_one(self): pass\n', encoding='utf-8')
            log = folder / 'suite.log'
            valid = 'test_one (test_sample.Sample.test_one) ... ok\nRan 1 test in 0.1s\n\nOK\n'
            log.write_text(valid, encoding='utf-8')
            self.assertEqual(verified_test_count(log, folder, []), 1)
            for text in (valid.replace('test_one', 'test_other'), valid.replace('OK', 'FAILED'), valid + valid):
                log.write_text(text, encoding='utf-8')
                with self.assertRaisesRegex(RuntimeError, 'complete verbose'):
                    verified_test_count(log, folder, [])
            os.utime(log, (1, 1))
            with self.assertRaisesRegex(RuntimeError, 'predate'):
                verified_test_count(log, folder, [])


class InstallerGuardTests(unittest.TestCase):
    def test_verification_build_only_uses_isolated_identity(self):
        raw = (TOOLS / 'verify_installer.ps1').read_bytes()
        self.assertTrue(raw.startswith(b'\xef\xbb\xbf'))
        script = raw.decode('utf-8-sig')
        self.assertIn("$appId = 'FineOpsWeeklyReport.CronVerification'", script)
        self.assertIn("'/DVerificationBuild=1'", script)
        self.assertIn('"/DInstallerAppId=$appId"', script)
        self.assertIn('"/DAppTitle=$appTitle"', script)
        self.assertIn('verified uninstaller hash', script)
        source = (ROOT / 'build' / 'FineOpsSetup.iss').read_text(encoding='utf-8-sig')
        self.assertIn('AppId={#InstallerAppId}', source)
        self.assertIn('InstallerAppId != "FineOpsWeeklyReport.CronVerification"', source)
        self.assertIn('AppTitle != "FineOps Cron验收"', source)

    @unittest.skipUnless(shutil.which('pwsh'), 'PowerShell 7 required')
    def test_refuses_unsafe_lifecycle_options_before_build(self):
        # A disposable script copy, with no compiler inputs, registry access or setup executable.
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / 'tools'
            folder.mkdir()
            script = folder / 'verify_installer.ps1'
            shutil.copyfile(TOOLS / script.name, script)
            guard = '''
function Start-Process { throw 'process attempted' }
function Get-ItemProperty { throw 'registry attempted' }
function New-Item { throw 'filesystem write attempted' }
function Test-Path { throw 'filesystem lookup attempted' }
$cases = @(
    @(@{}, 'require both'),
    @(@{ Run=$true }, 'require both'),
    @(@{ Run=$true; Finish=$true }, 'require both'),
    @(@{ Run=$true; IsolatedIdentity=$true; IsolatedSetupPath='release.exe' }, 'External setup'),
    @(@{ Run=$true; IsolatedIdentity=$true; CompileOnly=$true }, 'CompileOnly cannot'),
    @(@{ Run=$true; IsolatedIdentity=$true; Finish=$true; KeepInstalled=$true }, 'mutually exclusive')
)
foreach ($case in $cases) {
    $options = $case[0]
    try { & ./tools/verify_installer.ps1 @options; throw 'unexpected acceptance' }
    catch { if ($_.Exception.Message -notlike "*$($case[1])*") { throw } }
}
'''
            result = subprocess.run(['pwsh', '-NoProfile', '-NonInteractive', '-Command', guard],
                                    cwd=tmp, capture_output=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse((Path(tmp) / 'test-results').exists())
