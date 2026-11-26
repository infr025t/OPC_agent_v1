"""No desktop actions: the launcher process and console input are mocked."""
import contextlib
import io
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from desktop_launcher import launch


class DesktopLauncherTests(unittest.TestCase):
    def setUp(self):
        self.output = io.StringIO()
        self.capture = contextlib.redirect_stdout(self.output)
        self.capture.__enter__()
        self.addCleanup(self.capture.__exit__, None, None, None)

    @patch('builtins.input', return_value='')
    @patch('desktop_launcher.subprocess.run', return_value=SimpleNamespace(returncode=0))
    def test_double_click_uses_project_script_and_keeps_console(self, run, console):
        self.assertEqual(launch([]), 0)
        command = run.call_args.args[0]
        project = Path(__file__).resolve().parents[1]
        self.assertEqual(command[0], 'powershell.exe')
        self.assertIn(str(project / 'start_project.ps1'), command)
        self.assertIn('-OpenBrowser', command)
        self.assertEqual(run.call_args.kwargs['cwd'], project)
        console.assert_called_once()

    @patch('builtins.input', return_value='')
    @patch('desktop_launcher.subprocess.run', return_value=SimpleNamespace(returncode=1))
    def test_failure_is_visible_and_preserves_exit_status(self, run, console):
        self.assertEqual(launch([]), 1)
        self.assertIn('启动失败', self.output.getvalue())
        console.assert_called_once()

    @patch('builtins.input', return_value='')
    @patch('desktop_launcher.subprocess.run', side_effect=FileNotFoundError('powershell.exe'))
    def test_missing_shell_does_not_close_console(self, run, console):
        self.assertEqual(launch([]), 1)
        self.assertIn('无法启动项目', self.output.getvalue())
        console.assert_called_once()

    @patch('builtins.input', return_value='')
    @patch('desktop_launcher.subprocess.run')
    @patch('desktop_launcher.Path.is_file', return_value=False)
    def test_missing_project_script_shows_repair_hint(self, exists, run, console):
        self.assertEqual(launch([]), 1)
        self.assertIn('完整项目目录', self.output.getvalue())
        run.assert_not_called()
        console.assert_called_once()

    @patch('builtins.input')
    @patch('desktop_launcher.subprocess.run', return_value=SimpleNamespace(returncode=0))
    def test_diagnostic_mode_does_not_open_browser_or_wait(self, run, console):
        self.assertEqual(launch(['--no-browser', '--no-pause']), 0)
        self.assertNotIn('-OpenBrowser', run.call_args.args[0])
        console.assert_not_called()


if __name__ == '__main__':
    unittest.main()
