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
    def test_chrome_home_is_opt_in_and_uses_a_normal_tab(self):
        with tempfile.TemporaryDirectory() as temp:
            app=Path(temp).resolve()/'我的资料 & PaperDesk'
            pref=app/'运行数据'/'首页浏览器.txt'
            pref.parent.mkdir(parents=True)
            chrome=Path(temp)/'Google'/'Chrome'/'Application'/'chrome.exe'
            chrome.parent.mkdir(parents=True)
            chrome.touch()
            with patch.dict(os.environ,{'ProgramW6432':temp}),patch.object(shortcuts.os,'startfile',create=True) as native,\
                 patch.object(shortcuts.subprocess,'Popen') as launch:
                pref.write_text('Chrome\n',encoding='utf-8-sig')
                shortcuts.open_home(app)
                launch.assert_called_once_with([str(chrome),(app/'首页.html').as_uri()])
                native.assert_not_called()
                pref.write_text('unknown --args',encoding='utf-8')
                shortcuts.open_home(app)
                native.assert_called_once_with(str(app/'首页.html'))
                launch.assert_called_once()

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
    def test_existing_archive_links_can_be_managed_in_place(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp).resolve()
            app=root/'installation'
            app.mkdir()
            (app/'archive.py').touch()
            with patch.object(shortcuts,'__file__',str(app/'shortcuts.py')),patch.object(
                 shortcuts,'folder',side_effect=lambda startup:root/('login' if startup else 'desktop')):
                self.assertEqual(shortcuts.desktop_request({'op':'status'}),dict(startup='off',desktop='off'))
                self.assertFalse((root/'login').exists())
                for name in ('startup','desktop'):
                    state=shortcuts.desktop_request(dict(op='set',name=name,enabled=True))
                    self.assertEqual(state[name],'on')
                    target=root/('login' if name=='startup' else 'desktop')/'PaperDesk.lnk'
                    exe,cwd,args=shortcuts.link_values(target)
                    self.assertEqual(cwd.resolve(),app)
                    self.assertIn('archive.py',args)
                    self.assertEqual('--open' in args,name=='desktop')
                self.assertEqual(shortcuts.desktop_request(dict(op='set',name='startup',enabled=False)),
                                 dict(startup='off',desktop='on'))
                self.assertFalse((root/'login'/'PaperDesk.lnk').exists())
                self.assertTrue((root/'desktop'/'PaperDesk.lnk').exists())

    def test_only_explicit_shortcut_operations_are_accepted(self):
        with patch.object(shortcuts,'folder') as get_folder,patch.object(shortcuts,'set_link') as write:
            for payload in (dict(op='delete'),dict(op='status',path='other'),
                            dict(op='set',name='other',enabled=True),
                            dict(op='set',name='startup',enabled='false'),
                            dict(op='set',name='desktop',enabled=False,path='arbitrary')):
                with self.assertRaises(ValueError):shortcuts.desktop_request(payload)
            write.assert_not_called()
            get_folder.assert_not_called()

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
