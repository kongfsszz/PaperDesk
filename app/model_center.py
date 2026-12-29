"""Private loopback UI. No static file tree, CORS, shell execution or global login changes."""
import argparse
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
from pathlib import Path
import secrets
import socket
import threading
import time
from urllib.parse import unquote
import webbrowser

from providers import Store, Problem

HERE = Path(__file__).resolve().parent
ADDR = "127.0.0.1"
PORT = 18741
URL = f"http://{ADDR}:{PORT}/"
ASSETS = {"/": ("settings.html", "text/html"),"/ui.css": ("ui.css","text/css"),
          "/appearance.css": ("appearance.css","text/css"),"/appearance.js": ("appearance.js","text/javascript"),
          "/ui.js": ("ui.js","text/javascript"),"/research": ("research.html","text/html"),
          "/research.css": ("research.css","text/css"),"/research.js": ("research.js","text/javascript"),
          "/review": ("review.html","text/html"),"/review.css": ("review.css","text/css"),
          "/review.js": ("review.js","text/javascript"),
          "/navigation.js": ("navigation.js","text/javascript"),"/navigation.css": ("navigation.css","text/css"),
          "/library": ("论文库.html","text/html"),"/library.js": ("library.js","text/javascript"),
          "/library.css": ("library.css","text/css"),
          "/paper.js": ("paper.js","text/javascript"),"/paper.css": ("paper.css","text/css"),
          "/workspace": ("workspace.html","text/html"),"/workspace.css": ("workspace.css","text/css"),
          "/workspace.js": ("workspace.js","text/javascript"),
          "/references.js": ("references.js","text/javascript"),
          "/translate": ("translate.html","text/html"),"/translate.js": ("translate.js","text/javascript"),
          "/translate.css": ("translate.css","text/css"),
          "/bilingual": ("bilingual.html","text/html"),"/bilingual.js": ("bilingual.js","text/javascript"),
          "/bilingual.css": ("bilingual.css","text/css"),
          "/translation-guide": ("translation_guide.html","text/html"),
          "/translation_guide.css": ("translation_guide.css","text/css")}


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(20)

    def answer(self,code,payload,kind="application/json",headers=None):
        if isinstance(payload,dict):
            payload=json.dumps(payload,ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", kind+"; charset=utf-8" if kind.startswith("text/") or kind=="application/json" else kind)
        self.send_header("Content-Length",str(len(payload)))
        for key,value in (headers or {}).items():
            self.send_header(key,str(value))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data: blob:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'; object-src 'none'")
        self.end_headers()
        try:
            self.wfile.write(payload)
        except OSError:
            pass

    def host_ok(self):
        return self.headers.get('Host')==self.server.host

    def do_GET(self):
        if not self.host_ok(): return self.answer(403,{})
        if self.path=="/ready.svg":
            return self.answer(200,b'<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1" id="paperdesk-local-v1"/>',"image/svg+xml")
        if re.fullmatch(r"/library/paper/[1-9][0-9]{0,9}",self.path):
            name,kind="paper.html","text/html"
        elif self.path in ASSETS:
            name,kind=ASSETS[self.path]
        else:
            return self.answer(404,{})
        self.server.last=time.monotonic()
        body=(HERE/name).read_bytes()
        self.answer(200,body,kind)

    def do_POST(self):
        pdf=(self.path=="/api/bilingual-pdf" or
             self.path=="/api/layout-pdf" and self.headers.get_content_type()=="application/pdf")
        if (not self.host_ok() or self.headers.get("Origin")!="http://"+self.server.host
                or not secrets.compare_digest(self.headers.get("X-Paperdesk","").encode('latin1'), self.server.nonce.encode('ascii'))
                or self.headers.get_content_type()!=("application/pdf" if pdf else "application/json")):
            return self.answer(403,{"error":"页面验证已过期，请刷新后再试。"})
        if self.path not in {"/api/"+x for x in ("state","models","save","remove","routes","test","ask","research","paper","review","preview","preview-rules","notice","library","codex-library","workspace","read-preview","desktop","translate","bilingual","bilingual-pdf","auto-translate","layout-pdf")}:
            return self.answer(404,{})
        if not self.server.busy.acquire(blocking=False):
            return self.answer(429,{"error":"有请求正在处理，请稍后重试。"})
        try:
            self.server.last=time.monotonic()
            size=int(self.headers.get('Content-Length','0'))
            if pdf:
                if not 0<size<=64*1024*1024:
                    return self.answer(413,{"error":"请选择 64 MB 以内的 PDF，较大文件请先归档。"})
                content=self.rfile.read(size)
                if len(content)!=size:
                    raise Problem('PDF 传输不完整，请重新选择。')
                if self.path=="/api/layout-pdf":
                    model=unquote(self.headers.get('X-Layout-Model',''),errors='strict')
                    return self.answer(200,self.server.translator.layouts.dispatch(
                        {'op':'prepare','model':model},content))
                return self.answer(200,self.server.bilingual.convert(content))
            limit=2100000 if self.path=="/api/review" else 140000
            if not 0<size<=limit: return self.answer(413,{"error":"请求过长，请缩小范围后重试。"})
            data=json.loads(self.rfile.read(size))
            if not isinstance(data,dict): raise ValueError()
            if size>140000 and data.get('op')!='assist-batch':
                return self.answer(413,{"error":"内容过长，请缩短后重试。"})
            if self.path=="/api/auto-translate":
                from auto_translate import options
                return self.answer(200,options(self.server.folder,data))
            if self.path=="/api/layout-pdf":
                result=self.server.translator.layouts.dispatch(data)
                if data.get('op')=='pdf':
                    content,headers=result
                    return self.answer(200,content,"application/pdf",headers)
                return self.answer(200,result)
            if self.path=="/api/bilingual":
                from auto_translate import has_layout_job
                if data.get('op')=='prepare' and has_layout_job(self.server.folder,data.get('rid')):
                    try:
                        plan=self.server.translator.layouts.archive(data['rid'])
                    except Problem:
                        # A scan or an unsupported layout may still have readable OCR text.
                        pass
                    else:
                        return self.answer(200,plan.reading())
                return self.answer(200,self.server.bilingual.dispatch(data))
            if self.path=="/api/translate":
                from local_translation import dispatch
                return self.answer(200,dispatch(self.server.folder,data))
            if self.path=="/api/desktop":
                if self.server.desktop is None:return self.answer(403,{"error":"请从当前安装的托盘打开工作台。"})
                try:result=self.server.desktop(data)
                except (OSError,RuntimeError):
                    return self.answer(400,{"error":"快捷方式未更改，请检查同名文件或 Windows 文件夹权限。"})
                return self.answer(200,result)
            if self.path in ("/api/workspace","/api/read-preview"):
                import workspace
                if self.path=="/api/read-preview":
                    return self.answer(200,workspace.preview(self.server.folder,data),"image/png")
                return self.answer(200,workspace.dispatch(self.server.folder,data))
            if self.path=="/api/codex-library":
                from codex_link import library_connection
                return self.answer(200,library_connection(self.server.folder))
            if self.path=="/api/library":
                from library_view import dispatch
                payload,kind=dispatch(self.server.folder,data)
                return self.answer(200,payload,kind)
            if self.path=="/api/review":
                from paper_review import handle
                jobs = self.server.review_jobs
                op = data.get('op')
                if op == 'assist-start':
                    jobs.submit(data)
                    return self.answer(200,jobs.snapshot())
                if op == 'assist-batch':
                    jobs.submit_batch(data)
                    return self.answer(200,jobs.snapshot())
                if op == 'assist-stop':
                    jobs.stop_batch(data.get('batch'),include_active=data.get('includeActive') is True)
                    return self.answer(200,jobs.snapshot())
                if op == 'assist-status':
                    return self.answer(200,jobs.snapshot(data.get('version'),data.get('compact') is True))
                result=handle(self.server.folder,data)
                if op in ('list','rescan'):
                    result['reviews'] = jobs.snapshot()
                if op in ('save','trash','restore'):
                    jobs.forget(result['id'])
                # The review page reports manual saves inline. Keep desktop notices for background imports.
                return self.answer(200,result)
            if self.path=="/api/notice":
                sent=bool(self.server.notice and self.server.notice('论文归档助手 · 通知测试','收件和分类完成后，系统会在此处提醒你。',force=True))
                return self.answer(200,dict(sent=sent))
            if self.path=="/api/preview":
                from paper_review import preview
                return self.answer(200,preview(self.server.folder,data),"image/png")
            if self.path=="/api/research":
                from research import dispatch
                return self.answer(200,dispatch(data,self.server.folder))
            if self.path=="/api/paper":
                from research_index import connect
                from retrieval import resolved
                with connect(self.server.folder) as db:
                    path=resolved(db,int(data['rid']),self.server.folder.parent)
                kind="application/pdf" if path.suffix.lower()==".pdf" else "application/octet-stream"
                return self.answer(200,path.read_bytes(),kind)
            result=self.server.db.dispatch(self.path[5:],data)
            self.answer(200,result)
        except Problem as e:
            self.answer(400,{"error":str(e)})
        except (ValueError,TypeError,KeyError):
            self.answer(400,{"error":"请检查输入内容。"})
        except Exception:
            self.answer(500,{"error":"本机服务遇到异常，请检查安装、网络和运行数据目录。"})
        finally:
            self.server.busy.release()


class Service(ThreadingHTTPServer):
    allow_reuse_address=False
    MAX_REQUESTS=4
    def __init__(self,folder=HERE/"运行数据",port=PORT):
        from review_assist import ReviewJobs
        self.folder=Path(folder).resolve()
        from bilingual import Reader
        self.bilingual=Reader(self.folder)
        from auto_translate import Worker
        self.translator=Worker(self.folder,self.bilingual)
        self.review_jobs=ReviewJobs(self.folder)
        self.notice=None
        self.desktop=None
        self.db=Store(folder)
        self.busy=threading.BoundedSemaphore(self.MAX_REQUESTS)
        self.nonce=secrets.token_urlsafe(32)
        self.last=time.monotonic()
        super().__init__((ADDR,port),Handler)
        self.host="%s:%d"%self.server_address

    def server_bind(self):
        if hasattr(socket,"SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        super().server_bind()

    def handle_error(self,*args):
        print("本机请求未完成。")

    def server_close(self):
        self.translator.close()
        super().server_close()

    def close_for_restart(self):
        self.shutdown()
        self.server_close()
        # Drain accepted POSTs, including saves, before the next process opens the library.
        for _ in range(self.MAX_REQUESTS):
            self.busy.acquire()


def running():
    check=http.client.HTTPConnection(ADDR,PORT,timeout=1)
    try:
        check.request('GET','/ready.svg')
        res=check.getresponse()
        return res.status==200 and b'paperdesk-local-v1' in res.read(250)
    except (OSError,http.client.HTTPException):
        return False
    finally:
        check.close()


def start(notice=None):
    try:
        srv=Service()
        srv.notice=notice
        from shortcuts import desktop_request
        srv.desktop=desktop_request
    except OSError:
        if running(): return None
        raise Problem("本机 18741 端口已被占用，请先关闭占用该端口的程序。")
    # A browser can enter via the local launcher. Unauthenticated GETs never receive a session.
    target = HERE/"运行数据"/"模型入口.js"
    tmp = target.with_suffix(".new")
    tmp.write_text("window.paperdeskEntrance="+json.dumps(srv.nonce)+";\n", encoding="utf-8")
    os.replace(tmp,target)
    srv.translator.start()
    threading.Thread(target=srv.serve_forever,daemon=True).start()
    from chatvault_link import start as start_vault
    start_vault(srv.folder)
    return srv


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--open",action="store_true")
    parser.add_argument("--idle",type=int,default=0)
    args=parser.parse_args()
    srv=start()
    if args.open:
        webbrowser.open((HERE/"模型设置.html").as_uri())
    if not srv:
        print("模型服务已运行",URL,flush=True)
        return
    print("论文工作台 · 模型设置",URL,"  关闭此窗口或按 Ctrl+C 停止。",flush=True)
    try:
        while not args.idle or srv.review_jobs.active() or time.monotonic()-srv.last<args.idle:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        srv.shutdown()
        srv.server_close()


if __name__=="__main__":
    try:
        main()
    except Problem as e:
        print(e)
        raise SystemExit(1)
