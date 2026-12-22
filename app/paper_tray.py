"""Windows notification area for the archive watcher. Uses only the Win32 shell and ctypes."""
import ctypes as c
from ctypes import wintypes as w
import os
from pathlib import Path
import threading
import uuid
from collections import deque
import explorer_window

TITLE = '论文归档助手'
WINDOW_CLASS = 'Paperdesk.Archive.Notification'
GUID = uuid.UUID('f01647dc-69d3-44c0-9e22-1f4653a6b4aa').bytes_le
LINKS = {
    1: ('打开首页', '首页.html'),
    8: ('打开论文库', '论文库.html'),
    2: ('研究工作台', '研究工作台.html'),
    7: ('论文写作与笔记', '论文写作.html'),
    6: ('核对与查重', '待确认核对.html'),
    3: ('打开收件箱', '00_收件箱'),
    4: ('归档文件夹', '论文库'),
    5: ('模型设置', '模型设置.html'),
}
EXIT = 9
RESTART = 10
WM_TRAY, WM_REFRESH = 0x8001, 0x8002
WM_NOTICE = 0x8003
NIF_INFO, NIN_BALLOONUSERCLICK = 16, 0x405
WM_CLOSE, WM_DESTROY, WM_TIMER = 0x10, 2, 0x113
WM_CONTEXTMENU, WM_RBUTTONUP, WM_LBUTTONDBLCLK, NIN_KEYSELECT = 0x7B, 0x205, 0x203, 0x401
NIM_ADD, NIM_MODIFY, NIM_DELETE, NIM_SETVERSION = 0, 1, 2, 4
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_GUID, NIF_SHOWTIP = 1, 2, 4, 32, 128

def indicator(waiting=0, errors=0, inferring=False, stopping=False, working=False):
    if stopping:
        return 'stop', '正在退出，等待当前任务完成'
    if inferring:
        return 'busy', '模型正在分析论文'
    if working:
        return 'busy', '正在归档论文'
    if errors:
        return 'warning', f'有 {errors} 份文件需要检查，打开论文库查看'
    if waiting:
        return 'busy', f'有 {waiting} 份文件等待处理'
    return 'watch', '正在监测收件箱'

LRESULT = c.c_ssize_t
WPARAM = c.c_size_t
WNDPROC = c.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, WPARAM, LRESULT)
class WNDCLASS(c.Structure):
    _fields_ = [('style', w.UINT), ('proc', WNDPROC), ('classExtra', c.c_int),
                ('windowExtra', c.c_int), ('instance', w.HINSTANCE), ('icon', w.HICON),
                ('cursor', w.HANDLE), ('background', w.HBRUSH), ('menu', w.LPCWSTR),
                ('name', w.LPCWSTR)]

class NOTIFYICONDATA(c.Structure):
    _fields_ = [('size', w.DWORD), ('hwnd', w.HWND), ('id', w.UINT), ('flags', w.UINT),
                ('callback', w.UINT), ('icon', w.HICON), ('tip', w.WCHAR*128),
                ('state', w.DWORD), ('mask', w.DWORD), ('info', w.WCHAR*256),
                ('version', w.UINT), ('title', w.WCHAR*64), ('infoFlags', w.DWORD),
                ('guid', c.c_ubyte*16), ('balloon', w.HICON)]

class IDENTIFIER(c.Structure):
    _fields_ = [('size', w.DWORD), ('hwnd', w.HWND), ('id', w.UINT), ('guid', c.c_ubyte*16)]

user = c.WinDLL('user32', use_last_error=True)
shell = c.WinDLL('shell32', use_last_error=True)
kernel = c.WinDLL('kernel32', use_last_error=True)
def api(lib, name, result, *args):
    fn = getattr(lib, name)
    fn.restype, fn.argtypes = result, args
    return fn

module = api(kernel,'GetModuleHandleW',w.HMODULE,w.LPCWSTR)
register = api(user,'RegisterClassW',w.ATOM,c.POINTER(WNDCLASS))
unregister = api(user,'UnregisterClassW',w.BOOL,w.LPCWSTR,w.HINSTANCE)
create = api(user,'CreateWindowExW',w.HWND,w.DWORD,w.LPCWSTR,w.LPCWSTR,w.DWORD,
             c.c_int,c.c_int,c.c_int,c.c_int,w.HWND,w.HMENU,w.HINSTANCE,c.c_void_p)
defproc = api(user,'DefWindowProcW',LRESULT,w.HWND,w.UINT,WPARAM,LRESULT)
destroy = api(user,'DestroyWindow',w.BOOL,w.HWND)
register_message = api(user,'RegisterWindowMessageW',w.UINT,w.LPCWSTR)
post = api(user,'PostMessageW',w.BOOL,w.HWND,w.UINT,WPARAM,LRESULT)
quit_loop = api(user,'PostQuitMessage',None,c.c_int)
get_message = api(user,'GetMessageW',c.c_int,c.POINTER(w.MSG),w.HWND,w.UINT,w.UINT)
translate = api(user,'TranslateMessage',w.BOOL,c.POINTER(w.MSG))
dispatch = api(user,'DispatchMessageW',LRESULT,c.POINTER(w.MSG))
load = api(user,'LoadImageW',w.HANDLE,w.HINSTANCE,w.LPCWSTR,w.UINT,c.c_int,c.c_int,w.UINT)
free_icon = api(user,'DestroyIcon',w.BOOL,w.HICON)
notify = api(shell,'Shell_NotifyIconW',w.BOOL,w.DWORD,c.POINTER(NOTIFYICONDATA))
icon_rect = api(shell,'Shell_NotifyIconGetRect',c.c_long,c.POINTER(IDENTIFIER),c.POINTER(w.RECT))
set_timer = api(user,'SetTimer',WPARAM,w.HWND,WPARAM,w.UINT,c.c_void_p)
kill_timer = api(user,'KillTimer',w.BOOL,w.HWND,WPARAM)
new_menu = api(user,'CreatePopupMenu',w.HMENU)
add_item = api(user,'AppendMenuW',w.BOOL,w.HMENU,w.UINT,WPARAM,w.LPCWSTR)
default_item = api(user,'SetMenuDefaultItem',w.BOOL,w.HMENU,w.UINT,w.UINT)
track = api(user,'TrackPopupMenu',w.UINT,w.HMENU,w.UINT,c.c_int,c.c_int,c.c_int,w.HWND,c.c_void_p)
free_menu = api(user,'DestroyMenu',w.BOOL,w.HMENU)
focus = api(user,'SetForegroundWindow',w.BOOL,w.HWND)
cursor = api(user,'GetCursorPos',w.BOOL,c.POINTER(w.POINT))
end_menu = api(user,'EndMenu',w.BOOL)
message_box = api(user,'MessageBoxW',c.c_int,w.HWND,w.LPCWSTR,w.LPCWSTR,w.UINT)
TASKBAR = register_message('TaskbarCreated')

def location():
    item = IDENTIFIER()
    item.size = c.sizeof(item)
    item.guid[:] = GUID
    rect = w.RECT()
    if icon_rect(c.byref(item), c.byref(rect)) >= 0:
        return rect.left,rect.top,rect.right,rect.bottom
    return None

class ArchiveTray:
    """The archive worker publishes changes. Only the GUI thread owns shell resources."""
    def __init__(self, root):
        self.root = Path(root)
        self.hwnd = None
        self.icons = {}
        self.state = 'busy','正在启动'
        self.stopping = False
        self.restart_requested = False
        self.has_reviews = None
        self.registered = False
        self.version4 = False
        self.error = None
        self.notices=deque(maxlen=6)
        self.notice_lock=threading.Lock()
        self.showing=False
        self.last_delivery=None
        self.ready = threading.Event()
        self.closed = threading.Event()
        self.thread = threading.Thread(target=self._run, name='PaperdeskTray', daemon=True)

    def start(self):
        self.thread.start()
        self.ready.wait(3)
        return self

    def update(self, waiting=0, errors=0, inferring=False, working=False):
        value = indicator(waiting, errors, inferring, self.stopping, working)
        if self.restart_requested:
            value = 'stop','正在重启，等待当前任务完成'
        if value != self.state:
            self.state = value
            if self.hwnd:
                post(self.hwnd, WM_REFRESH, 0, 0)

    def close(self):
        self.closed.set()
        if self.hwnd:
            post(self.hwnd, WM_CLOSE, 0, 0)
        if self.thread.is_alive():
            self.thread.join(3)

    def _notify(self):
        if self.closed.is_set():return
        data = self.data
        tag,status = self.state
        data.icon = self.icons[tag]
        data.tip = (TITLE+' · '+status+'\n双击打开论文库，右键查看菜单')[:127]
        if self.registered and notify(NIM_MODIFY, c.byref(data)):return
        self.registered = bool(notify(NIM_ADD,c.byref(data)))
        if not self.registered:
            # A shell reload can leave the old registration alive briefly.
            self.registered = bool(notify(NIM_MODIFY,c.byref(data)))
        if self.registered:
            kill_timer(self.hwnd,1)
            data.version = 4
            self.version4 = bool(notify(NIM_SETVERSION,c.byref(data)))
        else:
            # Retry only while Explorer is unavailable. There is no idle polling timer.
            set_timer(self.hwnd,1,5000,None)

    def popup(self, title, text):
        """Post to the existing shell thread. Bound the queue for bulk downloads."""
        if not self.hwnd or self.closed.is_set() or not self.registered:return False
        with self.notice_lock:
            if len(self.notices)>=4:
                self.notices.clear()
                self.notices.append(('多份论文正在处理','可在论文库中查看最新分类和待核对项。'))
            self.notices.append((title,text))
        return bool(post(self.hwnd,WM_NOTICE,0,0))

    def _deliver(self):
        if self.showing or self.closed.is_set():return
        with self.notice_lock:
            if not self.notices:return
            title,text=self.notices.popleft()
        data=NOTIFYICONDATA()
        data.size=c.sizeof(data);data.hwnd=self.hwnd;data.id=1
        data.guid[:]=GUID;data.flags=NIF_GUID|NIF_INFO
        def shorten(s,cap):
            return s.encode('utf-16-le')[:2*cap].decode('utf-16-le','ignore')
        data.title=shorten(title,63)
        data.info=shorten(text,255)
        data.infoFlags=1|16  # information, silent
        self.last_delivery=bool(notify(NIM_MODIFY,c.byref(data)))
        self.showing=bool(set_timer(self.hwnd,2,4500,None))

    def _action(self, command):
        if command in (EXIT,RESTART):
            if self.stopping or self.closed.is_set():return
            if command==RESTART and self.has_reviews and self.has_reviews():
                if message_box(self.hwnd,'重启会中断正在进行的审核，并清除尚未保存的审核建议。仍要重启吗？',
                               '重新启动 PaperDesk',0x134)!=6:return
            # Only this live tray can request a relaunch. A leftover stop file must never do so.
            self.restart_requested = command==RESTART
            try:
                (self.root/'运行数据'/'停止监测.flag').write_text('stop',encoding='utf8')
            except OSError:
                self.restart_requested = False
                self.popup('操作未完成','无法写入停止标记，请检查运行数据目录的权限。')
                return
            self.stopping = True
            self.update()
        elif command in (3,4):
            explorer_window.show(self.root/LINKS[command][1])
        elif command in LINKS:
            os.startfile(str(self.root/LINKS[command][1]))

    def _menu(self):
        menu = new_menu()
        if not menu:return
        try:
            add_item(menu,1,0,TITLE+' · '+self.state[1])
            add_item(menu,0x800,0,None)
            for key,(name,_) in LINKS.items():
                add_item(menu,0,key,name)
            default_item(menu,1,0)
            add_item(menu,0x800,0,None)
            add_item(menu,int(self.stopping),RESTART,'重新启动 PaperDesk')
            add_item(menu,int(self.stopping),EXIT,'退出归档助手')
            point=w.POINT()
            cursor(c.byref(point))
            focus(self.hwnd)
            # TPM_RIGHTBUTTON | TPM_RETURNCMD | TPM_NONOTIFY | TPM_BOTTOMALIGN
            command=track(menu,0x1A2,point.x,point.y,0,self.hwnd,None)
            post(self.hwnd,0,0,0)
            if command:self._action(command)
        finally:
            free_menu(menu)

    def _proc(self, hwnd, msg, wp, lp):
        try:
            if msg==WM_TRAY:
                ev=lp & 0xffff
                if ev in (WM_LBUTTONDBLCLK,NIN_KEYSELECT,NIN_BALLOONUSERCLICK):
                    self._action(1)
                elif ev==(WM_CONTEXTMENU if self.version4 else WM_RBUTTONUP):
                    self._menu()
                return 0
            if msg==TASKBAR and TASKBAR:
                self.registered=False
                self._notify()
                return 0
            if msg==WM_NOTICE or (msg==WM_TIMER and wp==2):
                if msg==WM_TIMER:
                    kill_timer(hwnd,2)
                    self.showing=False
                self._deliver()
                return 0
            if msg==WM_REFRESH or (msg==WM_TIMER and wp==1):
                self._notify()
                return 0
            if msg==WM_CLOSE:
                end_menu()
                destroy(hwnd)
                return 0
            if msg==WM_DESTROY:
                kill_timer(hwnd,1)
                kill_timer(hwnd,2)
                if self.registered:
                    notify(NIM_DELETE,c.byref(self.data))
                    self.registered=False
                self.hwnd=None
                quit_loop(0)
                return 0
        except Exception as exc:
            self.error=str(exc)
            return 0
        return defproc(hwnd,msg,wp,lp)

    def _run(self):
        wc=WNDCLASS()
        wc.instance=module(None)
        wc.name=WINDOW_CLASS
        wc.proc=WNDPROC(self._proc)
        atom=0
        try:
            for tag in ('watch','busy','warning','stop'):
                path=self.root/'托盘图标'/(tag+'.ico')
                # 32px source for Explorer, with icon frames for other scale factors.
                handle=load(None,str(path),1,32,32,0x10)
                if not handle:raise c.WinError(c.get_last_error())
                self.icons[tag]=handle
            atom=register(c.byref(wc))
            if not atom:raise c.WinError(c.get_last_error())
            # An invisible top-level tool window also receives Explorer's TaskbarCreated broadcast.
            self.hwnd=create(0x80,WINDOW_CLASS,TITLE,0x80000000,0,0,0,0,None,None,wc.instance,None)
            if not self.hwnd:raise c.WinError(c.get_last_error())
            data=self.data=NOTIFYICONDATA()
            data.size=c.sizeof(data)
            data.hwnd=self.hwnd
            data.id=1
            data.guid[:]=GUID
            data.flags=NIF_MESSAGE|NIF_ICON|NIF_TIP|NIF_GUID|NIF_SHOWTIP
            data.callback=WM_TRAY
            self._notify()
            self.ready.set()
            if self.closed.is_set():return
            message=w.MSG()
            while get_message(c.byref(message),None,0,0)>0:
                translate(c.byref(message))
                dispatch(c.byref(message))
        except Exception as exc:
            self.error=str(exc)
        finally:
            if self.hwnd:destroy(self.hwnd)
            if atom:unregister(WINDOW_CLASS,wc.instance)
            for icon in self.icons.values():free_icon(icon)
            self.icons.clear()
            self.ready.set()
