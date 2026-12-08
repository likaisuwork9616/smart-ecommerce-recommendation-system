from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import setup_recommendations as setup


class TestRecommendationSetup(unittest.TestCase):
    def setup_calls(self, *args, source_exists=True, platform="win32"):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            if source_exists:
                source = root / setup.ARCHIVE
                source.parent.mkdir(parents=True)
                source.touch()
            python = root / (".venv/Scripts/python.exe" if platform == "win32" else ".venv/bin/python")
            python.parent.mkdir(parents=True)
            python.touch()
            with (patch.object(setup, "ROOT", root), patch.object(setup, "run") as run,
                  patch.object(sys, "argv", ["setup_recommendations", *args]),
                  patch.object(sys, "platform", platform), patch.object(sys, "version_info", (3, 12))):
                setup.main()
            self.assertTrue(all(record.args[0] == python for record in run.call_args_list))
            return [record.args[1:] for record in run.call_args_list]

    def test_default_still_builds_product_rankings_directly(self):
        calls = self.setup_calls()
        self.assertEqual(len(calls), 4)
        self.assertEqual(calls[-2:], [('-m', 'api.rebuilt_index', '--build'), ('-m', 'scripts.verify_rebuilt_recommendation_api')])

    def test_linux_uses_the_venv_bin_interpreter(self):
        calls = self.setup_calls("--with-replays", platform="linux")
        self.assertEqual(calls[0][:3], ('-m', 'pip', '--disable-pip-version-check'))
        self.assertIn(('-m', 'api.rebuilt_categories', '--build'), calls)
        self.assertEqual(calls[-1], ('-B', '-m', 'scripts.rebuild_k1_replay'))

    def test_replay_option_builds_history_before_renderable_cases(self):
        self.assertEqual(self.setup_calls("--with-replays")[-8:], [
            ('-m', 'api.rebuilt_index', '--build'),
            ('-m', 'api.rebuilt_categories', '--build'),
            ('-B', '-m', 'api.rebuilt_visitors', '--build'),
            ('-m', 'scripts.verify_rebuilt_recommendation_api', '--with-categories', '--with-visitor'),
            ('-B', '-m', 'scripts.rebuild_browse_acceptance_inputs'),
            ('-B', '-m', 'scripts.rebuild_browse_replays'),
            ('-B', '-m', 'scripts.rebuild_basket_replays', '--reuse-verified'),
            ('-B', '-m', 'scripts.rebuild_k1_replay'),
        ])

    def test_two_backups_restore_without_the_retailrocket_source(self):
        with TemporaryDirectory() as temporary:
            index = Path(temporary).resolve() / 'index.zip'
            replay = index.with_name('replays.zip')
            index.touch()
            replay.touch()
            calls = self.setup_calls('--restore-backups', str(index), str(replay), source_exists=False)
        self.assertEqual(calls[-2:], [
            ('-B', '-m', 'scripts.backup_recommendation_replays', '--restore-pair', str(index), str(replay)),
            ('-m', 'scripts.verify_rebuilt_recommendation_api', '--with-visitor'),
        ])

    def test_bootstrap_is_available_before_site_packages_are_installed(self):
        help_result = subprocess.run([sys.executable, '-S', '-B', '-m', 'scripts.setup_recommendations', '--help'],
                                     capture_output=True, text=True, check=False)
        self.assertEqual(help_result.returncode, 0, help_result.stderr)
        self.assertIn('--with-replays', help_result.stdout)

    def test_second_process_stops_before_installation_and_can_retry_after_release(self):
        enter_cli = ('from pathlib import Path\nimport sys\nimport scripts.setup_recommendations as setup\n'
                     'setup.ROOT = Path(sys.argv.pop(1))\nsetup.main()')
        take_lock = ('from pathlib import Path\nimport sys\nfrom scripts.setup_recommendations import setup_lock\n'
                     'with setup_lock(Path(sys.argv[1])): print("setup lock acquired")')
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            with setup.setup_lock(root):
                result = subprocess.run([sys.executable, '-B', '-c', enter_cli, str(root), '--archive', 'input.zip'],
                                        cwd=setup.ROOT, capture_output=True, text=True, timeout=15, check=False)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn('setup is already running', result.stderr)
                self.assertFalse((root / '.venv').exists())
                self.assertFalse((root / setup.ARCHIVE).exists())
            after = subprocess.run([sys.executable, '-B', '-c', take_lock, str(root)], cwd=setup.ROOT,
                                   capture_output=True, text=True, timeout=15, check=False)
            self.assertEqual(after.returncode, 0, after.stderr)
            self.assertIn('setup lock acquired', after.stdout)


if __name__ == "__main__":
    unittest.main()
