"""本机论文收件箱。只处理本程序旁边 00_收件箱 内的直接子文件。"""
import argparse
import reminder_prefs
from contextlib import contextmanager
import hashlib
import html
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import subprocess
import sys
import time
from datetime import datetime
import unicodedata
from shortcuts import open_home
import fitz

HERE = Path(__file__).resolve().parent
VENUES = {
    'JOCN':'Journal of Optical Communications and Networking',
    'JLT':'Journal of Lightwave Technology',
    'JSAC':'IEEE Journal on Selected Areas in Communications',
    'TWC':'IEEE Transactions on Wireless Communications',
    'TMC':'IEEE Transactions on Mobile Computing',
    'IoTJ':'IEEE Internet of Things Journal',
    'TON':'IEEE/ACM Transactions on Networking',
    'TCOM':'IEEE Transactions on Communications',
    'OE':'Optics Express',
    'PTL':'IEEE Photonics Technology Letters',
    'Engineering':'Engineering',
    'BRM':'Behavior Research Methods',
}
CONFS = ('OFC','ECOC','ACP','ICOCN','ICC','GLOBECOM','INFOCOM','NSDI','SIGCOMM','CVPR','ICML','NeurIPS','ICLR','AAAI','MobiCom','CoNEXT','OFC/NFOEC')
YEAR = r'(?:19|20)\d{2}'

def normalize(s):
    return ' '.join(unicodedata.normalize('NFKC',s or '').replace('\u00ad','').split())

def namepart(s):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]+', ' - ',normalize(s)).strip(' .-')

def plausible(t):
    if re.search(r'^(?:untitled|microsoft|acrobat|word|proceedings of|pdf document|arxiv:)|\.(docx?|tex|pdf)$',t,re.I):
        return False
    return 8<=len(t)<=450 and (len(re.findall('[A-Za-z]',t))>=9 or len(re.findall('[\u4e00-\u9fff]',t))>=5)

def title_for(page,meta):
    t=normalize(html.unescape(meta.get('title') or ''))
    if plausible(t):
        return t,'文档属性'
    lines=[]
    for block in page.get_text('dict',flags=0)['blocks']:
        for line in block.get('lines',[]):
            if line['bbox'][1]>page.rect.height*.57 or abs(line['dir'][1])>.1:
                continue
            s=normalize(''.join(sp['text'] for sp in line['spans']))
            if len(s)<2 or re.search('^(research article|arxiv:|IEEE |https?://|OFC 20|©)',s,re.I):
                continue
            sz=max(sp['size'] for sp in line['spans'])
            if sz>=13:
                lines.append((round(sz,1),line['bbox'][1],s))
    if lines:
        size=max(l[0] for l in lines)
        selected=[l for l in lines if l[0]>=.94*size]
        t=normalize(' '.join(l[2] for l in sorted(selected,key=lambda x:x[1])[:6]))
        if plausible(t):
            return t,'首页排版推测'
    return '','题名不明'

def publication(meta, first):
    """只取刊期或明确的会议标识。DOI 串、版权、下载记录都不作出版年。"""
    sub=normalize(meta.get('subject'))
    header=normalize(first[:340])
    claims=[]
    def candidate(venue,year,source):
        claims.append((venue,year,source))
    for key,label in VENUES.items():
        for s,source in [(sub,'文档属性'),(header,'首页刊头')]:
            if not re.search(re.escape(label),s,re.I):
                continue
            if key=='Engineering' and not re.match(r'^Engineering\b',s,re.I):
                continue
            for pat in [re.escape(label)+r'\s*;\s*('+YEAR+r')\s*;',
                        re.escape(label)+r'\s*,?\s*Vol\.\s*\d+[^©;]{0,42}?\b('+YEAR+r')\b',
                        r'Vol\.\s*\d+[^©;]{0,42}?\b('+YEAR+r')\s*/\s*'+re.escape(label),
                        re.escape(label)+r',?\s*(?:\d+\s*)?\(('+YEAR+r')\)']:
                match=re.search(pat,s,re.I)
                if match:
                    candidate(key,match.group(1),source)
                    break
    for key in CONFS:
        v=re.escape(key)
        for line,source in [(sub,'文档属性')]+[(normalize(x),'首页会议标识') for x in first.splitlines() if key.casefold() in x.casefold()]:
            for pat in [r'\b'+v+r'\s*[\x27’\-]?\s*('+YEAR+r')\b',
                        r'^\s*('+YEAR+r')\s+(?:[^\n;]{1,140}?\()?'+v+r'\b',
                        r'\('+v+r'\)\s*;\s*('+YEAR+r')\b']:
                match=re.search(pat,line,re.I)
                if match:
                    candidate(key.replace('/','-'),match.group(1),source)
                    break
    if 'USENIX Symposium on Networked Systems Design and Implementation' in header:
        m=re.search(r'\b('+YEAR+r')\b',header)
        if m: candidate('NSDI',m.group(1),'首页会议标识')
    if claims:
        if len(set(p[:2] for p in claims))>1:
            return '','','刊会或年份冲突'
        return claims[0]
    if re.search(r'\barXiv\s*:\s*\d{4}\.\d+',first,re.I):
        return 'arXiv','','预印本，正式出版年未确认'
    return '','','刊会或年份不明'

def inspect_pdf(path):
    with fitz.open(str(path)) as doc:
        if doc.needs_pass or not doc.page_count or not doc.is_pdf or doc.is_repaired:
            raise ValueError('加密、缺页或需要修复')
        page=doc[0]
        meta=doc.metadata or {}
        title,ts=title_for(page,meta)
        first=page.get_text()
        venue,year,vs=publication(meta,first)
        from topic_rules import local,UNKNOWN
        name=local(dict(title=title or path.stem))['topic']
        topics=[name] if name!=UNKNOWN else []
        issues=[]
        if '中文译稿' in first[:200] or '中文译稿' in path.stem: issues.append('译稿，需关联原文')
        if not title: issues.append('题名不明')
        if not topics: issues.append('方向待定')
        if not venue or not year: issues.append(vs)
        return dict(title=title or path.stem,topic=topics[0] if topics else '',tags=topics,venue=venue,year=year,
                    basis='题名取自'+ts+'，刊会年份依据为'+vs,reason='、'.join(issues))

def file_id(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda:f.read(1024*512),b''): h.update(b)
    return h.hexdigest()

def regular(p):
    # 排除目录、符号链接、联接点等重解析项。
    info=p.lstat()
    return stat.S_ISREG(info.st_mode) and not getattr(info,'st_file_attributes',0)&0x400

def snapshot(path):
    s=path.stat()
    return s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_ino

def save_js(path, variable, data):
    tmp=path.with_suffix('.tmp')
    tmp.write_text('window.'+variable+'='+json.dumps(data,ensure_ascii=False).replace('<',r'\u003c')+';\n',encoding='utf-8')
    for wait in (0.02,0.08,0.2,0.5):
        try:
            os.replace(tmp,path)
            return
        except PermissionError:
            time.sleep(wait)
    os.replace(tmp,path)

@contextmanager
def catalog_write(root,skip_busy=False):
    """Mutual exclusion between the watcher and the optional standalone settings server."""
    import msvcrt
    from providers import Problem
    with (root/'运行数据'/'目录写入.lock').open('a+b') as f:
        f.seek(0)
        try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        except OSError as exc:
            if skip_busy:
                yield False
                return
            raise Problem('正在归档或更新另一份文献，请稍后再试。') from exc
        try:yield True
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)

class Archive:
    def __init__(self, root):
        self.root=Path(root).resolve()
        self.inbox=self.root/'00_收件箱'
        self.state=self.root/'运行数据'
        for folder in [self.inbox,self.state,self.root/'论文库',self.root/'重复下载']:
            self.checkdir(folder)
        self.db=sqlite3.connect(self.state/'目录.sqlite3')
        self.db.execute('CREATE TABLE IF NOT EXISTS records(id INTEGER PRIMARY KEY, digest TEXT, path TEXT, info TEXT, pending INTEGER)')
        self.db.execute('CREATE INDEX IF NOT EXISTS fingerprints ON records(digest)')
        self.seen={}
        self.errors={}
        self.muted_inbox=[]
        self.revision=0
        self.dirty=True
        self.recover()
        self.last_export=0
        self.inference=''
        self.tray=None
        self.latest=None
        self.received={}
        self.last_record=None
        self.mode=None
        self.config_mtime=None
        from knowledge import init
        init(self)

    def checkdir(self,folder):
        current=self.root
        for part in folder.relative_to(self.root).parts:
            if part in ('..','.'): raise OSError('禁止越过资料目录')
            current=current/part
            current.mkdir(exist_ok=True)
            if getattr(current.lstat(),'st_file_attributes',0)&0x400 or not current.is_dir() or current.resolve()!=current:
                raise OSError('不处理目录联接或快捷方式')

    def recover(self):
        for rid,digest,rel in self.db.execute('SELECT id,digest,path FROM records WHERE pending=1').fetchall():
            dest=self.root/rel
            if dest.is_file() and file_id(dest)==digest:
                self.db.execute('UPDATE records SET pending=0 WHERE id=?',(rid,))
            else:
                self.db.execute('DELETE FROM records WHERE id=?',(rid,))
        self.db.commit()

    def import_one(self,src,snap):
        from knowledge import inbox_one
        return inbox_one(self,src,snap)

    def export(self):
        from knowledge import fulltext_chunks,ocr_text
        from author_index import refresh
        authors=refresh(self.root,self.db)
        overlay=ocr_text(self.db,self.state)
        fulltext_chunks(self,overlay)
        rows=[]
        counts=dict(self.db.execute('SELECT record,available FROM indexed'))
        for rid,n in overlay:
            if not self.db.execute('SELECT 1 FROM pages WHERE record=? AND page=?',(rid,n)).fetchone():
                counts[rid]=counts.get(rid,0)+1
        sources={}
        for rid,source in self.db.execute('SELECT DISTINCT record,source FROM locations'):
            sources.setdefault(rid,[]).append(source)
        for rid,rel,raw,digest in self.db.execute('SELECT id,path,info,digest FROM records WHERE pending=0 ORDER BY id DESC'):
            item=json.loads(raw)
            if item.get('status')=='待确认':
                item['reminderKey']=reminder_prefs.paper_key(rid,digest)
            item.update(authors.get(rid,{}))
            item.update(id=rid,path=rel,exists=(self.root/rel).is_file(),sources=sources.get(rid,[]),indexedPages=counts.get(rid,0),volume=(rid-1)//18)
            rows.append(item)
        save_js(self.state/'目录.js','libraryRows',rows)
        self.revision=(self.state/'目录.js').stat().st_mtime_ns//1000
        self.dirty=False
        # Run only after an export. Empty polling cycles never touch the evidence DB.
        if rows or (self.state/'研究证据.sqlite3').is_file():
            try:
                from research_index import build
                build(self.state)
            except Exception as exc:
                # A failed secondary index can be rebuilt at the next query without moving any file.
                print('研究索引将在下次查询时补建',type(exc).__name__,flush=True)

    def notice(self,title,text,force=False):
        # Notification failures must never undo, or retry, a successful archive.
        try:
            from providers import Store
            if not force and not Store(self.state).archive['notify']:return False
            self.latest=dict(when=time.time(),title=title,text=text)
            return bool(self.tray and self.tray.popup(title,text))
        except Exception:return False

    def receipt(self,src,snap):
        if self.received.get(src)==snap:return
        self.received[src]=snap
        self.notice('论文已存入收件箱','下载已完成，正在核对题录和研究方向。')

    def pulse(self,active):
        config=self.state/'模型配置.json'
        try:
            changed=config.stat().st_mtime_ns if config.is_file() else 0
            if changed!=self.config_mtime:
                from providers import Store
                self.mode=Store(self.state).archive['mode']
                self.config_mtime=changed
        except Exception:self.mode=None
        catalog=self.state/'目录.js'
        if catalog.is_file():self.revision=catalog.stat().st_mtime_ns//1000
        if self.tray and active:
            self.tray.update(len(self.seen),len(self.errors),bool(self.inference))
        save_js(self.state/'状态.js','libraryHealth',dict(active=active,revision=self.revision,when=time.time(),waiting=len(self.seen),inference=self.inference,
                                                       tray=bool(active and self.tray and self.tray.registered),
                                                       archiveMode=self.mode,
                                                       notice=self.latest if self.latest and time.time()-self.latest['when']<25 else None,
                                                       mutedInbox=self.muted_inbox,
                                                       errors=[dict(name=k,error=v,reminderKey=reminder_prefs.inbox_key(k,self.seen[self.inbox/k][0])
                                                                    if self.inbox/k in self.seen else '') for k,v in self.errors.items()]))

    def scan(self, stable=6):
        self.checkdir(self.inbox)
        now=time.monotonic()
        found={}
        problems={}
        hidden=[]
        preferences=None
        for p in sorted(self.inbox.iterdir()):
            if (self.state/'停止监测.flag').exists():break
            if p.suffix.lower() not in ('.pdf','.caj') or p.name.startswith(('~','.')): continue
            if any(Path(str(p)+x).exists() for x in ('.part','.crdownload','.download','.tmp')): continue
            try:
                if not regular(p): continue
                snap=snapshot(p)
                if preferences is None:preferences=reminder_prefs.muted(self.state)
                key=reminder_prefs.inbox_key(p.name,snap)
                if key in preferences:
                    hidden.append(dict(name=p.name,reminderKey=key))
                    continue
                last=self.seen.get(p)
                if not last or last[0]!=snap:
                    found[p]=(snap,now)
                    continue
                found[p]=last
                if p.name in self.errors and now-last[1] < 300:
                    problems[p.name]=self.errors[p.name]
                    continue
                if now-last[1]<stable: continue
                if self.tray:self.tray.update(working=True)
                with catalog_write(self.root,skip_busy=True) as acquired:
                    if not acquired:continue
                    # A click can arrive while the scanner is waiting for the catalog lock.
                    if key in reminder_prefs.muted(self.state):
                        hidden.append(dict(name=p.name,reminderKey=key))
                        found.pop(p,None)
                        continue
                    self.last_record=self.imported_id=None
                    status=self.import_one(p,snap)
                    found.pop(p,None)
                    if self.dirty:self.export()
                if status=='重复下载':
                    self.notice('重复论文已保存','与库内文件内容相同，副本已放入“重复下载”。')
                elif self.last_record:
                    m=self.last_record
                    heading='论文已保存 · 待确认' if m['status']=='待确认' else '分类完成 · 已归档'
                    self.notice(heading,' / '.join([m['topic'],m.get('venue') or '刊会待核',m.get('year') or '年份待核'])+'\n'+m['zh'][:84])
                if status=='已入库' and self.imported_id:
                    try:
                        from auto_translate import enqueue as enqueue_translation
                        enqueue_translation(self.state,self.db,self.imported_id)
                    except Exception as exc:
                        print('自动翻译未能排队，归档已保留',type(exc).__name__,flush=True)
                if status=='已入库' and (self.state/'新文献深读.json').is_file():
                    try:
                        from research import enqueue
                        rid=self.db.execute('SELECT id FROM records WHERE pending=0 ORDER BY id DESC LIMIT 1').fetchone()
                        if rid:enqueue(self.state,rid[0])
                    except Exception as exc:
                        print('未能加入可选的深读队列',type(exc).__name__,flush=True)
            except Exception as exc:
                if p.name not in self.errors:
                    self.notice('论文暂未归档','请打开论文库查看原因。原文件仍保留在收件箱。')
                if p in found: found[p]=(found[p][0],now)
                problems[p.name]=str(exc)[:160]
                print('保留在收件箱',p.name,problems[p.name],flush=True)
        self.muted_inbox=hidden
        self.errors=problems
        self.seen=found
        self.received={p:s for p,s in self.received.items() if p in found}
        if self.dirty:
            with catalog_write(self.root,skip_busy=True) as acquired:
                if acquired:self.export()

def restart_watcher():
    # Preserve the launcher's interpreter isolation, without replaying --open or maintenance flags.
    args=[sys.executable]
    if sys.flags.ignore_environment:args.append('-E')
    if sys.flags.no_user_site:args.append('-s')
    args.extend(['-B','-u','-X','utf8',str(HERE/'archive.py'),'--restarted'])
    try:
        with (HERE/'运行数据'/'启动日志.txt').open('ab') as log:
            proc=subprocess.Popen(args,cwd=HERE,stdin=subprocess.DEVNULL,stdout=log,
                                  stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            if proc.wait(timeout=1.5)==0:return
        except subprocess.TimeoutExpired:
            return
    except OSError as exc:
        print('重新启动失败',type(exc).__name__,flush=True)
    import ctypes
    ctypes.windll.user32.MessageBoxW(None,'未能自动重启。请重新打开 PaperDesk，或查看“运行数据”里的启动日志。','PaperDesk',0x30)

def main():
    import msvcrt
    parser=argparse.ArgumentParser()
    parser.add_argument('--open',action='store_true')
    parser.add_argument('--restarted',action='store_true',help=argparse.SUPPRESS)
    parser.add_argument('--once',action='store_true')
    parser.add_argument('--init',action='store_true')
    parser.add_argument('--stop',action='store_true')
    opts=parser.parse_args()
    if opts.stop:
        (HERE/'运行数据'/'停止监测.flag').write_text('stop',encoding='utf8')
        print('已请求结束监测。当前文件处理完后停止。')
        return
    restart=False
    server=None
    with (HERE/'monitor.lock').open('a+b') as lock:
        try:
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            print('已启动一个归档进程。')
            if opts.open: open_home(HERE)
            return
        if not (opts.init or opts.once):
            (HERE/'运行数据'/'停止监测.flag').unlink(missing_ok=True)
        a=Archive(HERE)
        try:
            if not (opts.init or opts.once):
                try:
                    from paper_tray import ArchiveTray
                    a.tray=ArchiveTray(HERE).start()
                    if a.tray.error:print('托盘初始化失败',a.tray.error,flush=True)
                except Exception as exc:
                    print('托盘未启动，收件箱仍会运行',type(exc).__name__,flush=True)
            with catalog_write(HERE):a.export()
            a.pulse(False)
            if opts.init: return
            if not opts.once:
                try:
                    from model_center import start
                    server=start(notice=a.notice)
                    if a.tray and server:
                        a.tray.has_reviews=lambda:bool(server.review_jobs.snapshot()['jobs'])
                except Exception:
                    print('模型设置未启动。归档照常运行，可单独运行“02_启动工作台.cmd”查看原因。',flush=True)
            print('只监测',a.inbox,'\n右键任务栏托盘图标退出，或运行“停止归档.cmd”。',flush=True)
            if opts.open: open_home(HERE)
            while True:
                if (a.state/'停止监测.flag').exists():
                    restart=bool(a.tray and a.tray.restart_requested)
                    if restart:
                        if server:server.close_for_restart()
                        if 'research' in sys.modules:
                            from research import wait_for_readings
                            wait_for_readings()
                    print('停止监测。')
                    break
                a.scan()
                a.pulse(True)
                if opts.restarted:
                    a.notice('PaperDesk 已重新启动','收件箱监测已恢复。请从托盘重新打开工作台。')
                    opts.restarted=False
                if opts.once:
                    time.sleep(6.2)
                    a.scan()
                    break
                time.sleep(2)
        except KeyboardInterrupt:
            print('已停止。')
        finally:
            try:a.pulse(False)
            finally:
                if a.tray:a.tray.close()
                a.db.close()
    # Release monitor.lock and the old tray icon before the replacement attempts to start.
    if restart:restart_watcher()

if __name__=='__main__':
    if hasattr(sys.stdout,'reconfigure'): sys.stdout.reconfigure(errors='replace')
    main()
