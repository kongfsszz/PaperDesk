"""Opt-in Windows shortcuts, using Unicode Shell links for all installation paths."""
import ctypes
from contextlib import contextmanager
from pathlib import Path
import os
import subprocess
import sys
import threading
import uuid


def open_home(app):
    """A per-install preference, independent of Windows file and URL associations."""
    page=Path(app)/'首页.html'
    pref=Path(app)/'运行数据'/'首页浏览器.txt'
    try:
        use_chrome=pref.read_text(encoding='utf-8-sig').strip().casefold()=='chrome'
    except (OSError,UnicodeError):
        use_chrome=False
    if not use_chrome:
        os.startfile(str(page))
        return
    # The preference only accepts the browser name, never an executable or shell command.
    for base in ('ProgramW6432','ProgramFiles','ProgramFiles(x86)','LOCALAPPDATA'):
        folder_path=os.environ.get(base)
        if not folder_path or not Path(folder_path).is_absolute():continue
        chrome=Path(folder_path)/'Google'/'Chrome'/'Application'/'chrome.exe'
        if chrome.is_file():
            try:
                subprocess.Popen([str(chrome),page.resolve().as_uri()])
                return
            except OSError:
                continue
    ctypes.windll.user32.MessageBoxW(None,'未能启动 Google Chrome。请检查浏览器安装，或清空运行数据中的“首页浏览器.txt”后重试。','PaperDesk',0x30)


def folder(startup):
    # Resolve the real shell folders (including redirected desktops) for this user.
    buf=ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None,7 if startup else 16,None,0,buf)!=0 or not buf.value:
        raise RuntimeError('无法读取当前用户的 Windows 文件夹位置。')
    return Path(buf.value)


def guid(value):
    return (ctypes.c_ubyte*16).from_buffer_copy(uuid.UUID(value).bytes_le)


def method(obj,slot,result,*args):
    table=ctypes.cast(obj,ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(result,ctypes.c_void_p,*args)(table[slot])


def call(obj,slot,types,*values):
    hr=method(obj,slot,ctypes.c_long,*types)(obj,*values)
    if hr<0:raise OSError(f'Windows Shell 0x{hr & 0xffffffff:08X}')


@contextmanager
def shell_link():
    """Own one IShellLinkW / IPersistFile pair on the calling thread."""
    ole=ctypes.WinDLL('ole32')
    hr=ole.CoInitializeEx(None,2)
    # RPC_E_CHANGED_MODE means the caller has already initialized COM as MTA.
    if hr<0 and (hr & 0xffffffff)!=0x80010106:raise OSError('Windows COM 无法初始化')
    ptr=ctypes.c_void_p
    link,storage=ptr(),ptr()
    try:
        clsid=guid('00021401-0000-0000-C000-000000000046')
        iid=guid('000214F9-0000-0000-C000-000000000046')
        persist=guid('0000010b-0000-0000-C000-000000000046')
        result=ole.CoCreateInstance(clsid,None,1,iid,ctypes.byref(link))
        if result<0:raise OSError(f'Windows Shell 0x{result & 0xffffffff:08X}')
        call(link,0,[ptr,ptr],persist,ctypes.byref(storage))
        yield link,storage
    finally:
        for obj in (storage,link):
            if obj:method(obj,2,ctypes.c_ulong)(obj)
        if hr>=0:ole.CoUninitialize()


def link_values(path):
    with shell_link() as (link,storage):
        call(storage,5,[ctypes.c_wchar_p,ctypes.c_uint],str(path),0)  # Load, STGM_READ
        def read(slot):
            buf=ctypes.create_unicode_buffer(32768)
            types=[ctypes.c_void_p,ctypes.c_int]
            if slot==3:call(link,slot,types+[ctypes.c_void_p,ctypes.c_uint],buf,len(buf),None,0)
            else:call(link,slot,types,buf,len(buf))
            return buf.value
        return Path(read(3)),Path(read(8)),read(10)


def write_link(path,pythonw,app,arguments,startup):
    wide=ctypes.c_wchar_p
    with shell_link() as (link,storage):
        call(link,20,[wide],str(pythonw))  # SetPath
        call(link,9,[wide],str(app))       # SetWorkingDirectory
        call(link,11,[wide],arguments)     # SetArguments
        call(link,7,[wide],'PaperDesk · '+('登录后启动托盘和收件箱监测' if startup else '打开论文工作台首页'))
        call(link,17,[wide,ctypes.c_int],str(app/'托盘图标'/'watch.ico'),0)
        call(storage,6,[wide,ctypes.c_int],str(path),1)  # Save


def link_args(app,startup):
    # Standalone archive installations predate the virtual-environment launcher.
    if not (app/'desktop.py').is_file():
        return '-B "'+str(app/'archive.py')+'"'+('' if startup else ' --open')
    mode='background' if startup else 'start'
    return '-E -s -B -X utf8 "'+str(app/'desktop.py')+'" '+mode


def matches(path,pythonw,app,args):
    executable,working,arguments=link_values(path)
    # The Shell can expand 8.3 aliases even when the calling process used a short TEMP path.
    return (arguments==args and executable.resolve()==pythonw.resolve()
            and working.resolve()==app.resolve())


def link_status(app,pythonw,directory,startup):
    target=directory/'PaperDesk.lnk'
    if not os.path.lexists(target):return 'off'
    if target.is_symlink() or not target.is_file() or target.lstat().st_file_attributes & 0x400:
        return 'other'
    try:
        owned=matches(target,pythonw,app,link_args(app,startup))
    except OSError:return 'other'
    return 'on' if owned else 'other'


def set_link(app,pythonw,directory,*,startup,enable):
    target=directory/'PaperDesk.lnk'
    status=link_status(app,pythonw,directory,startup)
    if status=='other':
        raise RuntimeError('同名快捷方式不属于本次安装，已保留。请先核对 '+str(target))
    if enable and status=='off':
        if not pythonw.is_file() or not any((app/f).is_file() for f in ('desktop.py','archive.py')):
            raise RuntimeError('请先运行 01_安装环境.cmd。')
        directory.mkdir(parents=True,exist_ok=True)
        # Rename on Windows fails rather than overwriting a concurrently created link.
        tmp=directory/('PaperDesk-'+uuid.uuid4().hex+'.lnk')
        try:
            args=link_args(app,startup)
            write_link(tmp,pythonw,app,args,startup)
            if not matches(tmp,pythonw,app,args):
                raise RuntimeError('快捷方式校验失败，请检查安装路径。')
            tmp.rename(target)
        finally:tmp.unlink(missing_ok=True)
    elif not enable and status=='on':
        target.unlink()
    if link_status(app,pythonw,directory,startup)!=('on' if enable else 'off'):
        raise RuntimeError('无法确认快捷方式的状态，请检查文件夹权限。')
    return target


_lock=threading.Lock()


def desktop_request(data):
    """Only this installation and these two named links can be managed from the workbench."""
    if not isinstance(data,dict):raise ValueError()
    read=data=={'op':'status'}
    if not read and (set(data)!={'op','name','enabled'} or data['op']!='set'
                     or data['name'] not in ('desktop','startup') or type(data['enabled']) is not bool):
        raise ValueError()
    app=Path(__file__).resolve().parent
    pythonw=(app.parent/'.venv'/'Scripts'/'pythonw.exe' if (app/'desktop.py').is_file()
             else Path(sys.executable).with_name('pythonw.exe'))
    with _lock:
        if not read:
            startup=data['name']=='startup'
            set_link(app,pythonw,folder(startup),startup=startup,enable=data['enabled'])
        result={}
        for name in ('desktop','startup'):
            startup=name=='startup'
            try:
                status=link_status(app,pythonw,folder(startup),startup)
                result[name]='unavailable' if status=='off' and not pythonw.is_file() else status
            except (RuntimeError,OSError):result[name]='unavailable'
        return result


def configure(app,pythonw):
    print('PaperDesk · 当前 Windows 用户的桌面与自启设置')
    print('1   创建桌面快捷方式，双击打开首页')
    print('2   开启登录自启，只启动托盘和收件箱监测')
    print('3   关闭登录自启')
    print('4   移除桌面快捷方式')
    print('0   退出设置')
    while True:
        choice=input('\n请选择操作并回车  ').strip()
        if choice in ('','0'):return
        if choice not in ('1','2','3','4'):
            print('请输入 0 到 4 之间的数字。')
            continue
        startup=choice in ('2','3')
        enable=choice in ('1','2')
        location=set_link(app,pythonw,folder(startup),startup=startup,enable=enable)
        print('已设置。' if enable else '已取消。',location)
