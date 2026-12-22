"""Explorer focus tests. Never open or change the user's windows."""
from contextlib import nullcontext
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

import explorer_window as explorer


class ExplorerTests(unittest.TestCase):
    def setUp(self):
        self.user = Mock()
        self.user.GetForegroundWindow.return_value = 100
        self.folder = Path.cwd() / '示例 文件夹'

    def test_full_folder_url_not_window_title(self):
        folder = self.folder / '同名目录 #1'
        self.assertTrue(explorer._matches(folder.as_uri(), folder))
        self.assertFalse(explorer._matches((self.folder / '其他' / folder.name).as_uri(), folder))
        self.assertFalse(explorer._matches('https://example.invalid', folder))

    def test_restore_reused_window_and_raise_if_activation_denied(self):
        self.user.IsIconic.return_value = True
        self.user.SetForegroundWindow.return_value = False
        self.user.GetWindowLongW.return_value = 0
        explorer._raise_window(self.user, 200)
        self.user.ShowWindowAsync.assert_called_once_with(200, 9)
        self.user.SetForegroundWindow.assert_called_once_with(200)
        self.assertEqual([c.args[:2] for c in self.user.SetWindowPos.call_args_list], [(200, -1), (200, -2)])

    def test_keep_existing_pinned_window(self):
        self.user.IsIconic.return_value = False
        self.user.SetForegroundWindow.return_value = False
        self.user.GetWindowLongW.return_value = 8
        explorer._raise_window(self.user, 200)
        self.user.SetWindowPos.assert_not_called()

    def test_select_file_waits_for_its_folder(self):
        sample = self.folder / '样例 甲.pdf'
        self.user.IsIconic.return_value = False
        with patch.object(explorer.c, 'WinDLL', return_value=self.user), \
             patch.object(explorer.subprocess, 'Popen') as launch, \
             patch.object(explorer, '_windows', return_value=nullcontext('shell')), \
             patch.object(explorer, '_folder_window', side_effect=[None, 200]) as lookup, \
             patch.object(explorer.time, 'sleep'):
            explorer.show(sample, select=True)
        self.assertEqual(launch.call_args.args[0][-2:], ['/select,', str(sample)])
        lookup.assert_called_with('shell', self.folder)
        self.user.SetForegroundWindow.assert_called_once_with(200)
        self.user.ShowWindowAsync.assert_not_called()
        self.user.SetWindowPos.assert_not_called()

    def test_do_not_take_focus_back_after_user_switches(self):
        self.user.GetForegroundWindow.side_effect = [100, 300]
        with patch.object(explorer.c, 'WinDLL', return_value=self.user), \
             patch.object(explorer.os, 'startfile') as opened, \
             patch.object(explorer, '_windows', return_value=nullcontext('shell')), \
             patch.object(explorer, '_folder_window', return_value=200):
            explorer.show(self.folder)
        opened.assert_called_once_with(str(self.folder))
        self.user.SetForegroundWindow.assert_not_called()
        self.user.SetWindowPos.assert_not_called()
