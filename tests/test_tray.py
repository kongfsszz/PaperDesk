"""Exercise shell events and state transitions without adding icons to the user's desktop."""
import ctypes as c
import tempfile
from pathlib import Path
from unittest.mock import DEFAULT, patch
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
        with patch.object(tray.os,'startfile') as start,patch.object(self.icon,'_menu') as menu, \
             patch('explorer_window.show') as show:
            self.icon._proc(77,tray.WM_TRAY,0,(1<<16)|tray.WM_LBUTTONDBLCLK)
            start.assert_called_once_with(str(self.root/'首页.html'))
            self.icon._proc(77,tray.WM_TRAY,0,(1<<16)|tray.WM_CONTEXTMENU)
            menu.assert_called_once()
            self.icon._proc(77,tray.WM_TRAY,0,(1<<16)|tray.NIN_KEYSELECT)
            self.assertEqual(start.call_count,2)
            for k,(_,leaf) in tray.LINKS.items():
                self.icon._action(k)
                if leaf.endswith('.html'):
                    start.assert_called_with(str(self.root/leaf))
                    self.assertTrue((Path(tray.__file__).parent/leaf).is_file())
                else:
                    show.assert_called_with(self.root/leaf)

    def test_stop_uses_normal_flag(self):
        with patch.object(tray,'post'):
            self.icon._action(tray.EXIT)
            self.icon.update(1,0,True)
            self.assertEqual(self.icon.state[0],'stop')
            self.assertFalse(self.icon.restart_requested)
            self.assertEqual((self.root/'运行数据'/'停止监测.flag').read_text(),'stop')

    def test_restart_from_menu_disables_both_actions(self):
        with patch.multiple(tray,new_menu=DEFAULT,add_item=DEFAULT,default_item=DEFAULT,
                            cursor=DEFAULT,focus=DEFAULT,track=DEFAULT,post=DEFAULT,free_menu=DEFAULT) as api:
            api['track'].side_effect=[tray.RESTART,tray.EXIT]
            self.icon._menu()
            items=api['add_item'].call_args_list
            self.assertEqual([c.args[1:] for c in items[-2:]],
                             [(0,tray.RESTART,'重新启动 PaperDesk'),(0,tray.EXIT,'退出归档助手')])
            self.icon.update(2,0,True)
            self.assertIn('重启',self.icon.state[1])
            self.assertEqual((self.root/'运行数据'/'停止监测.flag').read_text(),'stop')
            self.icon._menu()
            self.assertEqual([c.args[1] for c in items[-2:]],[1,1])
            self.assertTrue(self.icon.restart_requested)

    def test_cancel_restart_keeps_active_review(self):
        self.icon.has_reviews=lambda:True
        with patch.object(tray,'message_box',return_value=7) as prompt:
            self.icon._action(tray.RESTART)
        prompt.assert_called_once()
        self.assertFalse(self.icon.stopping or self.icon.restart_requested)
        self.assertFalse((self.root/'运行数据'/'停止监测.flag').exists())

    def test_restart_launches_once_after_shutdown(self):
        import archive, model_center, msvcrt
        self.icon.hwnd=None
        def launch(args,**kwargs):
            self.assertTrue(self.icon.closed.is_set())
            start.return_value.close_for_restart.assert_called_once()
            with (self.root/'monitor.lock').open('r+b') as lock:
                msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
            self.assertEqual(args[-2:],[str(self.root/'archive.py'),'--restarted'])
            self.assertNotIn('--open',args)
            return proc.return_value
        with patch.object(archive,'HERE',self.root),patch.object(archive.sys,'argv',['archive.py','--open']), \
             patch.object(archive,'open_home'),patch.object(tray.ArchiveTray,'start',return_value=self.icon), \
             patch.object(model_center,'start') as start,patch.object(archive.time,'sleep'), \
             patch.object(archive.Archive,'scan',side_effect=lambda:self.icon._action(tray.RESTART)), \
             patch.object(c.windll.user32,'MessageBoxW') as failure, \
             patch.object(archive.subprocess,'Popen',side_effect=launch) as proc:
            start.return_value.review_jobs.snapshot.return_value={'jobs':[]}
            proc.return_value.wait.return_value=0
            archive.main()
            proc.assert_called_once()
            failure.assert_not_called()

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
