"""Verified data snapshots. Restoration always targets a new, isolated directory."""
from contextlib import closing
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import shutil
import sqlite3
import sys
import tempfile
import threading
import uuid
import zipfile

from archive import catalog_write
from providers import Problem
from workspace import DB_NAME, database, require

HERE=Path(__file__).resolve().parent
CATALOG='目录.sqlite3'
RESEARCH='研究证据.sqlite3'
DATABASES=(CATALOG,RESEARCH,DB_NAME)
AREAS=('论文库','重复下载','论文回收站','待确认')
PATTERN=re.compile(r'PaperDesk-\d{8}-\d{6}-[a-f0-9]{8}\.zip')
BLOCK=1024*1024
FORMAT='PaperDesk-data-1'


def folder(root,name):
    p=root/name
    require(p.resolve()==p and not p.is_symlink(),'目录路径异常。')
    p.mkdir(exist_ok=True)
    require(p.is_dir() and not getattr(p.lstat(),'st_file_attributes',0)&0x400,'目录不可用。')
    return p


def backup_dir(state):
    return folder(state.parent,'本地备份')


def db_read(path):
    require(path.is_file() and path.resolve()==path,'缺少可用的数据文件。')
    return closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=18))


def validate_name(name):
    require(isinstance(name,str) and name and '\\' not in name and ':' not in name and '\x00' not in name)
    parts=name.split('/')
    require(not any(x in ('','.','..') or x.endswith((' ','.')) or PureWindowsPath(x).is_reserved() for x in parts))
    ok=(parts[0] in AREAS and len(parts)>=2 and PurePosixPath(name).suffix.lower() in ('.pdf','.caj'))
    ok=ok or (parts[0]=='运行数据' and len(parts)==2 and parts[1] in DATABASES)
    ok=ok or bool(re.fullmatch(r'运行数据/逐页识别/[0-9a-f]{64}\.json',name))
    require(ok,'备份含不支持的文件。')


def records(state):
    with db_read(state/CATALOG) as db:
        result={}
        for path,digest in db.execute('SELECT path,digest FROM records WHERE pending IN (0,2)'):
            name=path.replace('\\','/')
            validate_name(name)
            require(name.split('/')[0] in AREAS and name not in result,'目录中的归档路径异常。')
            result[name]=digest
    return result


def counts(state):
    with db_read(state/DB_NAME) as db:
        notes,drafts=db.execute("""SELECT count(rid),count(project) FROM entries WHERE deleted=0""").fetchone()
        projects=db.execute('SELECT count(*) FROM projects').fetchone()[0]
    with db_read(state/RESEARCH) as db:
        reviews=db.execute('SELECT count(*) FROM reviews').fetchone()[0]
    return dict(notes=notes,fragments=drafts,projects=projects,reviews=reviews)


def copy_stream(src,dest=None):
    h=hashlib.sha256()
    for chunk in iter(lambda:src.read(BLOCK),b''):
        h.update(chunk)
        if dest:dest.write(chunk)
    return h.hexdigest()


def copy_databases(state,temp):
    with database(state):
        pass
    if not (state/RESEARCH).exists():
        from research_index import build
        build(state)
    with catalog_write(state.parent):
        for name in DATABASES:
            with db_read(state/name) as src, closing(sqlite3.connect(temp/name)) as dst:
                src.backup(dst,pages=512)
                require(dst.execute('PRAGMA quick_check').fetchone()[0]=='ok','本地数据库检查未通过。')


def create(state,progress=lambda *_:None):
    root=state.parent
    dest=backup_dir(state)
    now=datetime.now()
    target=dest/('PaperDesk-'+now.strftime('%Y%m%d-%H%M%S-')+uuid.uuid4().hex[:8]+'.zip')
    with tempfile.TemporaryDirectory(dir=dest,prefix='.creating-') as tmp:
        temp=Path(tmp)
        progress('正在复制数据库',0,1)
        copy_databases(state,temp)
        papers=records(temp)
        inputs={name:root/name for name in papers}
        for name in DATABASES:inputs['运行数据/'+name]=temp/name
        for path in (state/'逐页识别').glob('*.json'):
            if re.fullmatch(r'[a-f0-9]{64}\.json',path.name):
                inputs['运行数据/逐页识别/'+path.name]=path
        meta=dict(format=FORMAT,created=now.isoformat(timespec='seconds'),papers=len(papers),
                  files={},**counts(temp))
        require(sum(p.stat().st_size for p in inputs.values())+16*BLOCK<shutil.disk_usage(dest).free,
                '可用空间不足，请先腾出磁盘空间。')
        part=temp/'new.zip'
        with zipfile.ZipFile(part,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=2) as out:
            for i,(name,path) in enumerate(inputs.items()):
                validate_name(name)
                require(path.resolve()==path and path.is_file(),'原件缺失或路径发生变化。')
                progress('正在备份原件与记录',i,len(inputs))
                info=zipfile.ZipInfo.from_file(path,name)
                info.compress_type=zipfile.ZIP_STORED if name in papers else zipfile.ZIP_DEFLATED
                with path.open('rb') as src,out.open(info,'w',force_zip64=True) as dst:
                    digest=copy_stream(src,dst)
                if name in papers:
                    require(digest==papers[name],'有原件内容已变化，未创建不完整备份。')
                meta['files'][name]=digest
            out.writestr('manifest.json',json.dumps(meta,ensure_ascii=False).encode())
        check(part,progress=progress)
        require(not target.exists())
        os.rename(part,target)
    return target


def manifest(z):
    info=z.getinfo('manifest.json')
    require(info.file_size<=32*BLOCK,'备份目录过大。')
    meta=json.loads(z.read(info))
    require(isinstance(meta,dict) and meta.get('format')==FORMAT and isinstance(meta.get('files'),dict),
            '备份格式不符。')
    files=meta['files']
    require(set(z.namelist())==set(files)|{'manifest.json'} and len(z.infolist())==len(files)+1,'备份目录不完整。')
    require(len({name.casefold() for name in files})==len(files),'存在重复路径。')
    require(all('运行数据/'+name in files for name in DATABASES),'备份缺少数据库。')
    for name in files:validate_name(name)
    return meta


def check(path,dest=None,progress=lambda *_:None):
    require(path.resolve()==path and path.is_file(),'备份文件不可用。')
    with zipfile.ZipFile(path) as z:
        meta=manifest(z)
        if dest:
            require(sum(i.file_size for i in z.infolist())+32*BLOCK<shutil.disk_usage(dest).free,'还原空间不足。')
        for i,(name,digest) in enumerate(meta['files'].items()):
            progress('正在还原并校验' if dest else '正在逐项校验',i,len(meta['files']))
            with z.open(name) as src:
                if dest:
                    target=dest/name
                    require(target.resolve()==target and target.is_relative_to(dest))
                    target.parent.mkdir(parents=True,exist_ok=True)
                    with target.open('xb') as dst:actual=copy_stream(src,dst)
                else:
                    actual=copy_stream(src)
            require(actual==digest,'校验失败，请选择另一份备份。')
    return meta


def install_reader(dest):
    # The ZIP can contain data only. Program files come from this installation.
    from model_center import ASSETS
    trusted={name for name,_ in ASSETS.values()}
    trusted.update("""archive bibliography caj_reader codex_link duplicate_review knowledge library_view model_center
                  paper_ai paper_review paper_tray paperdesk_mcp providers reading_extract research research_index
                  retrieval source_probe topic_rules workspace writing_match claim_review citations snapshots""".split())
    trusted.update(['待确认核对.html','模型设置.html','研究工作台.html','论文写作.html','library_examples.js'])
    if (HERE/'source_links.py').is_file():trusted.add('source_links.py')
    for name in trusted:
        if '.' not in name:name+='.py'
        src=HERE/name
        require(src.resolve()==src and src.is_file(),'当前工作台文件不完整，无法生成恢复副本。')
        shutil.copyfile(src,dest/name)
    icons=folder(dest,'托盘图标')
    for icon in ('watch','stop','busy','warning'):
        shutil.copyfile(HERE/'托盘图标'/(icon+'.ico'),icons/(icon+'.ico'))
    exe=Path(sys.executable).with_name('python.exe') if os.name=='nt' else Path(sys.executable)
    cmd=['@echo off','setlocal DisableDelayedExpansion','chcp 65001 >nul','cd /d "%~dp0" || exit /b 1',
         '"'+str(exe).replace('%','%%')+'" -E -s -B -X utf8 -c "import model_center,sys;sys.exit(int(model_center.running()))"',
         'if errorlevel 1 (echo 请先退出正在运行的工作台，再打开副本。 & pause & exit /b 1)',
         '"'+str(exe).replace('%','%%')+'" -E -s -B -X utf8 archive.py --open','if errorlevel 1 pause','']
    (dest/'启动恢复副本.cmd').write_bytes('\r\n'.join(cmd).encode('utf8'))


def restore(state,path,progress=lambda *_:None):
    parent=folder(state.parent,'恢复副本')
    final=parent/('PaperDesk-'+datetime.now().strftime('%Y%m%d-%H%M%S-')+uuid.uuid4().hex[:6])
    with tempfile.TemporaryDirectory(dir=parent,prefix='.restore-') as temp:
        root=Path(temp)/'data'
        root.mkdir()
        meta=check(path,root,progress)
        data=root/'运行数据'
        for name in DATABASES:
            with db_read(data/name) as db:
                require(db.execute('PRAGMA quick_check').fetchone()[0]=='ok','恢复副本的数据库检查失败。')
        papers=records(data)
        require(papers=={n:d for n,d in meta['files'].items() if n.split('/')[0] in AREAS},'原件与目录不一致。')
        require(all(meta[k]==v for k,v in counts(data).items()),'笔记或复核记录不匹配。')
        install_reader(root)
        from archive import Archive
        progress('正在重建离线目录',0,1)
        app=Archive(root)
        try:
            app.export()
            app.pulse(False)
        finally:app.db.close()
        require(not final.exists())
        os.rename(root,final)
    return final


class Manager:
    def __init__(self,state):
        self.state=state
        self.lock=threading.RLock()
        self.job={}
        self.result=None

    def progress(self,stage,done,total):
        with self.lock:self.job.update(stage=stage,done=done,total=total)

    def run(self,op,path):
        try:
            if op=='create':
                result=create(self.state,self.progress)
                message='已创建并校验 '+result.name
            elif op=='verify':
                check(path,progress=self.progress)
                message='校验通过，备份内所有文件与清单一致。'
            else:
                result=restore(self.state,path,self.progress)
                self.result=result
                message='已创建独立副本。先退出当前工作台，再双击副本中的“启动恢复副本.cmd”。'
            with self.lock:self.job=dict(active=False,message=message,restored=op=='restore')
        except Exception as e:
            with self.lock:self.job=dict(active=False,error=str(e) if isinstance(e,Problem) else
                      '未完成。请检查空间、文件是否缺失及备份格式。现用资料未被替换。')

    def handle(self,d):
        op=d.get('op')
        folder_path=backup_dir(self.state)
        if op=='list':
            items=[]
            for p in sorted(folder_path.glob('PaperDesk-*.zip'),reverse=True):
                if not PATTERN.fullmatch(p.name) or p.resolve()!=p:continue
                try:
                    with zipfile.ZipFile(p) as z:
                        meta=manifest(z)
                        summary={k:meta[k] for k in ('created','papers','notes','projects','fragments','reviews')}
                except Exception:summary={'invalid':True}
                items.append(dict(name=p.name,size=p.stat().st_size,**summary))
            return dict(items=items,path=str(folder_path),job=self.job.copy())
        if op=='status':return dict(job=self.job.copy())
        if op in ('open','open-restored'):
            target=folder_path if op=='open' else self.result or folder(self.state.parent,'恢复副本')
            require(target.is_dir() and target.resolve()==target)
            os.startfile(str(target))
            return dict(ok=True)
        require(op in ('create','verify','restore'))
        path=None
        if op!='create':
            name=d.get('name')
            require(isinstance(name,str) and PATTERN.fullmatch(name))
            path=folder_path/name
            if op=='restore':require(d.get('confirm')==name,'请确认要恢复的文件。')
        with self.lock:
            require(not self.job.get('active'),'已有备份任务正在进行。')
            self.job=dict(active=True,stage='准备中',done=0,total=1)
            threading.Thread(target=self.run,args=(op,path),daemon=True).start()
        return dict(job=self.job.copy())
