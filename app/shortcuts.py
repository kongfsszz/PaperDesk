"""Opt-in, per-installation Windows shortcuts. Never ship a machine-specific .lnk."""
import ctypes
import os
from pathlib import Path
import subprocess


def folder(startup):
    # Resolve the real shell folders (including redirected desktops) for this user.
    buf=ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None,7 if startup else 16,None,0,buf)!=0 or not buf.value:
        raise RuntimeError('无法读取当前用户的 Windows 文件夹位置。')
    return Path(buf.value)


# All paths and arguments are passed as process data, never as PowerShell expressions.
_LINK=r"""
$ErrorActionPreference='Stop'
$file=$env:PD_LINK
$sh=New-Object -ComObject WScript.Shell
function Test-OwnedLink($item) {
    return ($item.TargetPath -eq $env:PD_PYTHON -and
            $item.WorkingDirectory -eq $env:PD_DIR -and
            $item.Arguments -eq $env:PD_ARGS)
}
if(Test-Path -LiteralPath $file) {
    $info=Get-Item -LiteralPath $file -Force
    if($info.PSIsContainer -or ($info.Attributes -band [IO.FileAttributes]::ReparsePoint)) {exit 3}
    $item=$sh.CreateShortcut($file)
    if(-not (Test-OwnedLink $item)) {exit 3}
    if($env:PD_ACTION -eq 'remove') {
        Remove-Item -LiteralPath $file -ErrorAction Stop
        if(Test-Path -LiteralPath $file) {exit 4}
    }
    exit 0
}
if($env:PD_ACTION -eq 'remove') {exit 0}
$item=$sh.CreateShortcut($file)
$item.TargetPath=$env:PD_PYTHON
$item.Arguments=$env:PD_ARGS
$item.WorkingDirectory=$env:PD_DIR
$item.IconLocation=$env:PD_ICON
$item.Description=$env:PD_DESC
$item.WindowStyle=1
$item.Save()
if(-not (Test-Path -LiteralPath $file -PathType Leaf)) {exit 4}
if(-not (Test-OwnedLink ($sh.CreateShortcut($file)))) {exit 4}
"""


def set_link(app,pythonw,directory,*,startup,enable):
    target=directory/'PaperDesk.lnk'
    mode='background' if startup else 'start'
    if enable and (not pythonw.is_file() or not (app/'desktop.py').is_file()):
        raise RuntimeError('请先运行 01_安装环境.cmd。')
    if enable:directory.mkdir(parents=True,exist_ok=True)
    if not directory.is_dir():return target
    if target.is_symlink():raise RuntimeError('已存在同名链接，未修改。')
    args='-E -s -B -X utf8 "'+str(app/'desktop.py')+'" '+mode
    env=dict(os.environ,PD_LINK=str(target),PD_PYTHON=str(pythonw),PD_DIR=str(app),
             PD_ARGS=args,PD_ACTION='create' if enable else 'remove',
             PD_ICON=str(app/'托盘图标'/'watch.ico')+',0',
             PD_DESC='PaperDesk · '+('登录后启动托盘和收件箱监测' if startup else '打开论文工作台首页'))
    shell=Path(os.environ['SystemRoot'])/'System32'/'WindowsPowerShell'/'v1.0'/'powershell.exe'
    result=subprocess.run([str(shell),'-NoLogo','-NoProfile','-NonInteractive','-Command',_LINK],
                          env=env,timeout=30,capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode==3:
        raise RuntimeError('同名快捷方式不属于本次安装，已保留。请先核对 '+str(target))
    if result.returncode:
        raise RuntimeError('快捷方式设置失败，请检查 Windows 脚本权限和文件夹写入权限。')
    return target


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
