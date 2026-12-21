"""Windows shortcut tests use generated folders only, never the user's shell folders."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import desktop
import shortcuts


class LauncherTests(unittest.TestCase):
    def test_home_and_silent_login_share_one_monitor(self):
        with tempfile.TemporaryDirectory() as temp:
            data=Path(temp)
            (data/'目录.sqlite3').touch()
            with patch.object(desktop,'DATA',data),patch.object(desktop,'installed'),\
                    patch.object(desktop,'listening',side_effect=[False,True]),\
                    patch.object(desktop,'ready',return_value=True),\
                    patch.object(desktop.time,'sleep'),patch.object(desktop.subprocess,'Popen') as proc,\
                    patch.object(desktop.os,'startfile',create=True) as opened:
                desktop.start(open_home=False)
                opened.assert_not_called()
                self.assertIn('archive.py',proc.call_args.args[0])
                desktop.start()
                proc.assert_called_once()
                opened.assert_called_once_with(str(desktop.APP/'首页.html'))

    def test_busy_port_never_opens_a_different_library(self):
        with tempfile.TemporaryDirectory() as temp:
            data=Path(temp)
            (data/'目录.sqlite3').touch()
            with patch.object(desktop,'DATA',data),patch.object(desktop,'installed'),\
                    patch.object(desktop,'listening',return_value=True),patch.object(desktop,'ready',return_value=False),\
                    patch.object(desktop.subprocess,'Popen') as proc,patch.object(desktop.os,'startfile',create=True) as opened:
                with self.assertRaises(RuntimeError):desktop.start(open_home=False)
                proc.assert_not_called()
                opened.assert_not_called()

    def test_settings_are_opt_in(self):
        with patch('builtins.input',return_value=''),patch('builtins.print'),\
                patch.object(shortcuts,'folder') as folders,patch.object(shortcuts,'set_link') as manage:
            shortcuts.configure(Path('.'),Path('pythonw.exe'))
            folders.assert_not_called()
            manage.assert_not_called()

    @unittest.skipUnless(os.name=='nt','Requires Windows shell')
    def test_create_verify_conflict_and_remove(self):
        with tempfile.TemporaryDirectory() as temp:
            base=Path(temp)/"测试 & user's folder"
            app=base/'app'
            app.mkdir(parents=True)
            (app/'desktop.py').touch()
            pythonw=Path(sys.executable).with_name('pythonw.exe')
            for startup in (True,False):
                dest=base/('login' if startup else 'desktop')
                def change(on,mode=startup):
                    return shortcuts.set_link(app,pythonw,dest,startup=mode,enable=on)
                link=change(True)
                self.assertTrue(link.is_file())
                contents=link.read_bytes()
                self.assertGreater(len(contents),64)
                self.assertEqual(change(True),link)
                with self.assertRaises(RuntimeError):change(False,not startup)
                with self.assertRaises(RuntimeError):change(True,not startup)
                self.assertEqual(link.read_bytes(),contents)
                change(False)
                self.assertFalse(link.exists())
                change(False)
