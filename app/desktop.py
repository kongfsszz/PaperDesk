"""Windows launcher for a fresh personal library. No history scanning or account transfer."""
from contextlib import closing
import http.client
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import time

APP=Path(__file__).resolve().parent
BASE=APP.parent
ENV=BASE/'.venv'
PY=ENV/'Scripts'/'python.exe'
DATA=APP/'运行数据'
PORT=18741
FLAGS=getattr(subprocess,'CREATE_NO_WINDOW',0)


def check_platform():
    if sys.platform!='win32' or sys.version_info<(3,10) or sys.maxsize<2**32 or sys.implementation.name!='cpython':
        raise RuntimeError('请安装 Windows 64 位标准版 CPython 3.10 或更高版本，推荐 3.11。')
    if (sys.version_info[:2]>(3,14) or getattr(sys,'_is_gil_enabled',lambda:True)() is False):
        print('此 Python 版本没有经过验证。如依赖安装失败，请使用标准版 Python 3.11 x64。')
    with closing(sqlite3.connect(':memory:')) as db:
        db.execute("CREATE VIRTUAL TABLE sample USING fts5(text)")
        db.execute("SELECT json_extract('[1]','$[0]')")


def installed():
    if not PY.is_file() or not (ENV/'pyvenv.cfg').is_file():
        raise RuntimeError('尚未安装。请先双击 01_安装环境.cmd。')


def run_py(*args):
    subprocess.run([str(PY),'-E','-s','-B','-X','utf8',*args],cwd=APP,check=True)


def install():
    check_platform()
    print('工作台位置  ',BASE)
    print('Python  ',sys.version.split()[0],'· 64 位')
    if ENV.exists() and (ENV.is_symlink() or ENV.resolve()!=ENV or not (ENV/'pyvenv.cfg').exists()):
        raise RuntimeError('.venv 位置已被其他文件占用，请把原始 ZIP 解压到新的空目录。')
    if not PY.exists():
        print('1 / 3  创建专属 Python 环境…',flush=True)
        import venv
        venv.EnvBuilder(with_pip=False).create(ENV)
    installed()
    # An interrupted install may already have python.exe but no pip.
    present=subprocess.run([str(PY),'-E','-s','-B','-c',
                            "import importlib.util,sys;sys.exit(importlib.util.find_spec('pip') is None)"],cwd=APP)
    if present.returncode:
        print('正在初始化 pip…',flush=True)
        run_py('-m','ensurepip','--upgrade','--default-pip')
    print('2 / 3  安装 PDF 和网络组件…',flush=True)
    run_py('-m','pip','--disable-pip-version-check','install','--only-binary=:all:',
           '--timeout','45','--retries','2','-r',str(BASE/'requirements.txt'))
    run_py('-m','pip','check')
    print('3 / 3  验证组件并初始化本地索引…',flush=True)
    run_py(str(APP/'desktop.py'),'check')
    if not (DATA/'目录.sqlite3').is_file():
        run_py('archive.py','--init')
    if not (DATA/'研究证据.sqlite3').is_file():
        run_py('-c','from research_index import build; build()')
    print('\n安装完成。请双击 02_启动工作台.cmd。首次安装默认用本地规则。')
    print('如需桌面图标或登录自启，双击 05_桌面与自启.cmd。')


def verify():
    check_platform()
    import fitz, requests, archive, model_center, paper_review, paper_tray, research, knowledge, paperdesk_mcp
    if not hasattr(fitz,'open'):
        raise RuntimeError('找不到 PyMuPDF，请重新运行安装。')
    print('环境检查通过。Python',sys.version.split()[0], 'PyMuPDF',fitz.VersionBind,
          'requests',requests.__version__,'SQLite',sqlite3.sqlite_version)


def listening():
    try:
        with socket.create_connection(('127.0.0.1',PORT),timeout=.4):
            return True
    except OSError:
        return False


def ready():
    # A different local installation may be using the same port. Check our own lock and heartbeat.
    try:
        import msvcrt
        with (APP/'monitor.lock').open('r+b') as lock:
            try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
            except OSError:pass
            else:
                msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)
                return False
        text=(DATA/'状态.js').read_text(encoding='utf-8')
        health=json.loads(text.split('=',1)[1].strip().removesuffix(';'))
        if not health['active'] or time.time()-health['when']>360:return False
        from model_center import running
        return (DATA/'模型入口.js').is_file() and running()
    except (KeyError,IndexError,ValueError,OSError,http.client.HTTPException):
        return False


def start(open_home=True):
    installed()
    if not (DATA/'目录.sqlite3').is_file():
        raise RuntimeError('初始化没有完成，请重新运行 01_安装环境.cmd。')
    if listening():
        if not ready():
            raise RuntimeError('端口 18741 已被占用。若其他工作台仍在运行，请先从托盘退出后重试。')
    else:
        log=DATA/'启动日志.txt'
        with log.open('ab') as output:
            proc=subprocess.Popen([str(PY),'-E','-s','-B','-u','-X','utf8','archive.py'],
                cwd=APP,stdin=subprocess.DEVNULL,stdout=output,stderr=subprocess.STDOUT,creationflags=FLAGS)
        for i in range(160):
            time.sleep(.25)
            if ready():break
            if proc.poll() is not None:raise RuntimeError('工作台启动失败，请查看 app\\运行数据\\启动日志.txt。')
        else:
            raise RuntimeError('启动时间较长。请查看托盘状态，或打开 app\\运行数据\\启动日志.txt。')
    if open_home:
        import shortcuts
        shortcuts.open_home(APP)


def shortcuts():
    from shortcuts import configure
    configure(APP,PY.with_name('pythonw.exe'))


def stop():
    if not DATA.exists():
        print('工作台尚未初始化。')
        return
    run_py('archive.py','--stop')


def codex():
    installed()
    from codex_link import executable, library_connection
    cli=executable()
    print('此操作仅在当前 Windows 用户的 Codex 中注册 paperdesk 只读检索工具。')
    print('查询结果会进入发起查询的 Codex 对话。不会复制其他人的账号或密钥。')
    existing=subprocess.run([cli,'mcp','get','paperdesk','--json'],cwd=APP,capture_output=True,timeout=20,creationflags=FLAGS)
    if existing.returncode==0:
        print('已有同名工具，保留原有配置并检查连接。')
    else:
        # Require a successful catalog read before creating a new registration.
        catalog=subprocess.run([cli,'mcp','list','--json'],cwd=APP,capture_output=True,
                               check=True,timeout=25,creationflags=FLAGS)
        entries=json.loads(catalog.stdout)
        if not isinstance(entries,list) or any(m.get('name')=='paperdesk' for m in entries):
            raise RuntimeError('无法确认已有配置，未进行更改。请检查 codex mcp get paperdesk。')
        if input('确认添加请输入 Y 并按回车，直接回车取消  ').strip().lower()!='y':
            print('已取消。')
            return
        subprocess.run([cli,'mcp','add','paperdesk','--',str(PY),'-I','-S','-B',str(APP/'paperdesk_mcp.py')],
                       cwd=APP,timeout=30,check=True,creationflags=FLAGS)
    result=library_connection(DATA)
    print('连接正常。已注册',result['tools'],'个工具，可检索',result['papers'],'份已归档论文。')
    print('在 Codex 新对话中提问，例如「查我的论文库，比较几篇论文的实验方法，并附上原句和文件页码」。')


if __name__=='__main__':
    os.chdir(APP)
    actions={'install':install,'start':start,'check':verify,'stop':stop,'codex':codex,
             'background':lambda:start(open_home=False),'shortcuts':shortcuts}
    try:
        actions[sys.argv[1]]()
    except (Exception,KeyboardInterrupt) as exc:
        message=str(exc) if not isinstance(exc,subprocess.CalledProcessError) else '请查看上方报错并重新运行此步骤。'
        if sys.executable.lower().endswith('pythonw.exe'):
            if sys.argv[1:2]==['background']:
                if DATA.is_dir():
                    with (DATA/'启动日志.txt').open('a',encoding='utf-8') as output:
                        print(time.strftime('%Y-%m-%d %H:%M:%S'),'登录自启失败。',message,file=output)
            else:
                import ctypes
                ctypes.windll.user32.MessageBoxW(None,message,'PaperDesk',0x30)
            sys.exit(1)
        print('\n操作未完成。',message)
        print('请参阅 00_安装与使用说明.pdf 中的常见问题。')
        sys.exit(1)
