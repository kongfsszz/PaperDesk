"""Exercise shell events and state transitions without adding icons to the user's desktop."""
import ctypes as c
import tempfile
from pathlib import Path
from unittest.mock import patch
import unittest
import paper_tray as tray

class NotificationTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        (self.root/'运行数据').mkdir()
        self.icon=tray.ArchiveTray(self.root)
        self.icon.hwnd=77

    def test_states_and_idle(self):
        with patch.object(tray,'post') as post:
            self.icon.update()
            self.assertEqual(self.icon.state[0],'watch')
            for _ in range(25):self.icon.update()
            post.assert_called_once_with(77,tray.WM_REFRESH,0,0)
            self.icon.update(1)
            self.assertEqual(self.icon.state[0],'busy')
            self.icon.update(3,1)
            self.assertEqual(self.icon.state[0],'warning')
            self.icon.update(3,1,True)
            self.assertIn('模型',self.icon.state[1])

    def test_click_menu_and_keyboard(self):
        self.icon.version4=True
        with patch.object(tray.os,'startfile') as start,patch.object(self.icon,'_menu') as menu:
            self.icon._proc(77,tray.WM_TRAY,0,(1<<16)|tray.WM_LBUTTONDBLCLK)
            start.assert_called_once_with(str(self.root/'论文库.html'))
            self.icon._proc(77,tray.WM_TRAY,0,(1<<16)|tray.WM_CONTEXTMENU)
            menu.assert_called_once()
            self.icon._proc(77,tray.WM_TRAY,0,(1<<16)|tray.NIN_KEYSELECT)
            self.assertEqual(start.call_count,2)
            for k,(_,leaf) in tray.LINKS.items():
                self.icon._action(k)
                start.assert_called_with(str(self.root/leaf))
                if leaf.endswith('.html'):
                    self.assertTrue((Path(tray.__file__).parent/leaf).is_file())

    def test_stop_uses_normal_flag(self):
        with patch.object(tray,'post'):
            self.icon._action(tray.EXIT)
            self.icon.update(1,0,True)
            self.assertEqual(self.icon.state[0],'stop')
            self.assertEqual((self.root/'运行数据'/'停止监测.flag').read_text(),'stop')

    def test_explorer_restart_and_cleanup(self):
        self.icon.data=tray.NOTIFYICONDATA()
        self.icon.icons['busy']=1
        with patch.object(tray,'notify',return_value=1) as send,patch.object(tray,'kill_timer'),patch.object(tray,'quit_loop'):
            self.icon._notify()
            self.icon._notify()
            self.icon._proc(77,tray.TASKBAR,0,0)
            self.icon._proc(77,tray.WM_DESTROY,0,0)
            self.assertEqual([x.args[0] for x in send.call_args_list],[0,4,1,0,4,2])
            self.assertFalse(self.icon.registered)

    def test_shell_unavailable(self):
        self.icon.data=tray.NOTIFYICONDATA()
        self.icon.icons['busy']=1
        with patch.object(tray,'notify',side_effect=[0,0,1,1]),patch.object(tray,'set_timer') as retry,patch.object(tray,'kill_timer') as stop:
            self.icon._notify()
            retry.assert_called_once()
            self.icon._proc(77,tray.WM_TIMER,1,0)
            self.assertTrue(self.icon.registered)
            stop.assert_called_once()

    def test_silent_notification_queue(self):
        self.icon.registered=True
        notices=[]
        def capture(code,p):
            data=c.cast(p,c.POINTER(tray.NOTIFYICONDATA)).contents
            notices.append((code,data.title,data.info,data.infoFlags));return 1
        with patch.object(tray,'post',return_value=1),patch.object(tray,'notify',side_effect=capture),patch.object(tray,'set_timer',return_value=2),patch.object(tray,'kill_timer'):
            self.assertTrue(self.icon.popup('论文已存入收件箱','准备中'))
            self.icon._proc(77,tray.WM_NOTICE,0,0)
            self.icon.popup('分类完成','生物学')
            self.icon._proc(77,tray.WM_NOTICE,0,0)
            self.assertEqual(len(notices),1)
            self.icon._proc(77,tray.WM_TIMER,2,0)
            self.assertEqual(notices,[(1,'论文已存入收件箱','准备中',17),(1,'分类完成','生物学',17)])
            self.assertTrue(self.icon.last_delivery)

if __name__=='__main__':unittest.main()
