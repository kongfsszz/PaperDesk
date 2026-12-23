"""Run python -B -m unittest test_model_center. Only fake data and local HTTP endpoints."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import requests
from model_center import Service
from providers import Store, Problem

FAKE = "paperdesk-unit-fixture"


class Stub(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def response(self,r):
        self.send_response(200)
        self.send_header("Content-Type","application/json")
        self.end_headers()
        self.wfile.write(json.dumps(r).encode())

    def do_GET(self):
        if self.path=="/v1/models":
            self.response({"data":[{"id":"mock-one"},{"id":"mock-two"}]})
        else:
            self.send_error(404)

    def do_POST(self):
        d=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        auth=self.headers.get('Authorization')=="Bearer "+FAKE
        if self.path=="/v1/messages" and self.headers.get('x-api-key')==FAKE:
            self.response({"content":[{"type":"text","text":"messages"}]})
        elif self.path=="/v1/responses" and auth and d.get("store") is False and d["input"]:
            self.response({"output":[{"type":"message","content":[{"type":"output_text","text":"responses"}]}]})
        elif self.path=="/v1/chat/completions" and auth and d["messages"][0]["content"]:
            self.response({"choices":[{"message":{"content":"chat"}}]})
        else:
            self.send_error(401)


class TestCenter(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory(prefix='paperdesk-unit-')
        self.addCleanup(self.folder.cleanup)
        self.db=Store(self.folder.name)
        stub=ThreadingHTTPServer(("127.0.0.1",0),Stub)
        self.background(stub)
        self.base='http://127.0.0.1:%d/v1'%stub.server_port
        self.profile=dict(id="new",protocol="chat",name="示例",base=self.base,
                          key=FAKE,model="mock-one",revision=0)

    def background(self,server):
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def test_external_protocols(self):
        self.assertEqual(len(self.db.dispatch("models",self.profile)["models"]),2)
        for i,protocol in enumerate(("chat","responses","messages")):
            draft=dict(self.profile,protocol=protocol,name=protocol,revision=i)
            self.assertTrue(self.db.dispatch('test',draft)['ok'])
            saved=self.db.dispatch("save",draft)
            self.assertNotIn(FAKE,json.dumps(saved))
            self.assertNotIn('secret',json.dumps(saved))
            self.assertNotIn(FAKE,self.db.path.read_text(encoding="utf-8"))
            fresh=Store(self.folder.name)
            out=fresh.dispatch("ask",dict(task="read",id=saved['selected'],revision=i+1,text="sample"))
            self.assertEqual(out["reply"],protocol)
        with self.assertRaises(Problem):
            self.db.dispatch("save",self.profile)

    def test_origin_and_credential_binding(self):
        saved=self.db.dispatch("save",self.profile)
        p=next(p for p in saved["providers"] if not p["builtin"])
        for change in (dict(base=self.base+"/other"),dict(protocol="messages"),
                       dict(base="http://example.org"),dict(base=self.base+"?key=X")):
            with self.assertRaises(Problem):
                self.db.dispatch("test",dict(p,**change))
        assigned={"read":p["id"],"ask":"codex","classify":"codex::paper-example"}
        self.db.dispatch("routes",dict(revision=1,routes=assigned))
        self.assertEqual(Store(self.folder.name).routes,assigned)
        with self.assertRaises(Problem):
            self.db.dispatch("remove",dict(id=p["id"],revision=2))
        with patch("providers.invoke",return_value={"reply":"ok"}) as mock:
            self.db.dispatch("ask",dict(id=assigned["classify"],task="classify",revision=2,text="x"))
            self.assertEqual(mock.call_args.args[0]["model"],"paper-example")
        self.db.dispatch("routes",dict(revision=2,routes=dict(assigned,read="codex")))
        self.db.dispatch("remove",dict(id=p["id"],revision=3))
        self.assertNotIn(p["id"],self.db.providers)

    def test_http(self):
        server=Service(self.folder.name,port=0)
        self.background(server)
        origin="http://"+server.host
        with requests.Session() as s:
            s.trust_env=False
            self.assertNotIn(server.nonce,s.get(origin).text)
            self.assertEqual(s.get(origin+'/运行数据/模型配置.json').status_code,404)
            for where,ticket,expected in [(origin,"",403),("https://example.com",server.nonce,403),
                                          (origin,server.nonce,200)]:
                h={"Origin":where,"X-Paperdesk":ticket}
                self.assertEqual(s.post(origin+"/api/state",json={},headers=h).status_code,expected)

    def test_codex_does_not_downgrade(self):
        with patch('codex_link.LocalCodex.call',return_value={'account':{'type':'apiKey'}}):
            from codex_link import LocalCodex
            with self.assertRaises(Problem):
                LocalCodex().account()

    def test_shared_navigation_and_library(self):
        from test_review import seed
        root=Path(self.folder.name).resolve()
        seed(root)
        server=Service(root/'运行数据',port=0)
        self.background(server)
        origin='http://'+server.host
        with requests.Session() as s:
            s.trust_env=False
            for route in ('/', '/review', '/research', '/library','/workspace'):
                page=s.get(origin+route)
                self.assertEqual(page.status_code,200)
                self.assertIn('id="desk-header"',page.text)
                self.assertIn('navigation.js',page.text)
                self.assertNotIn(server.nonce,page.text)
                self.assertNotIn('example-1.pdf',page.text)
            for route in ('/appearance.js','/appearance.css','/navigation.js','/navigation.css','/library.js','/library.css','/workspace.js','/workspace.css'):
                self.assertEqual(s.get(origin+route).status_code,200)
            for route in ('/运行数据/目录.js','/api/library','/论文库/example-1.pdf'):
                self.assertEqual(s.get(origin+route).status_code,404)
            def call(op,**data):
                return s.post(origin+'/api/library',json=dict(op=op,**data))
            self.assertEqual(call('catalog').status_code,403)
            with patch('library_view.os.startfile') as opened:
                self.assertEqual(call('open-original',rid=1).status_code,403)
                opened.assert_not_called()
            for route in ('/api/workspace','/api/backups','/api/read-preview','/api/desktop'):
                self.assertEqual(s.post(origin+route,json={'op':'list'}).status_code,403)
            s.headers.update({'Origin':origin,'X-Paperdesk':server.nonce})
            self.assertEqual(s.post(origin+'/api/desktop',json={'op':'status'}).status_code,403)
            server.desktop=lambda d:dict(startup='on',desktop='off')
            self.assertEqual(s.post(origin+'/api/desktop',json={'op':'status'}).json(),dict(startup='on',desktop='off'))
            for route in ('/','/library','/research','/workspace','/review'):
                page=s.get(origin+route).text
                self.assertIn('appearance.css',page)
                self.assertLess(page.index('appearance.js'),page.index('<body'))
            self.assertEqual(s.post(origin+'/api/workspace',json={'op':'catalog'}).json()['papers'],[])
            for op in ('list','create','restore'):
                self.assertEqual(s.post(origin+'/api/backups',json={'op':op}).status_code,404)
            self.assertFalse((root/'本地备份').exists())
            home=s.get(origin+'/library').text
            self.assertIn('id="homePanel"',home)
            self.assertIn('id="libraryMain"',home)
            self.assertNotIn('backupEntry',home)
            self.assertNotIn('tabBackup',s.get(origin+'/workspace').text)
            self.assertEqual(len(call('catalog').json()['rows']),3)
            self.assertTrue(call('pages',volume=0).json()['pages'])
            self.assertEqual(call('pages',volume='../').status_code,400)
            paper=root/'论文库/example-1.pdf'
            pdf=call('original',rid=1)
            self.assertEqual(pdf.content,paper.read_bytes())
            self.assertEqual(pdf.headers['Content-Type'],'application/pdf')
            with patch('library_view.os.startfile') as opened:
                preview=call('open-original',rid=1,page=1).json()
                self.assertEqual((preview['page'],preview['pages']),(1,1))
                self.assertTrue(preview['image'].startswith('iVBOR'))
                self.assertIn('reading',preview['text'])
                self.assertEqual(call('open-original',rid=1,page=2).status_code,400)
                self.assertEqual(call('open-original',rid=1,source='inbox-show').status_code,400)
                opened.assert_not_called()
                for data in ({'path':'unknown.pdf'},{'rid':True},{'rid':-1},{'rid':999}):
                    self.assertEqual(call('open-original',**data).status_code,400)
                paper.write_bytes(b'changed fixture')
                self.assertEqual(call('open-original',rid=1).status_code,400)
                opened.assert_not_called()
            self.assertEqual(call('original',rid=1).status_code,400)
            with patch('explorer_window.show') as opened:
                for key,folder in [('inbox','00_收件箱'),('archive','论文库'),('duplicates','重复下载')]:
                    self.assertEqual(call('folder',key=key).status_code,200)
                    opened.assert_called_with(root/folder)
                self.assertEqual(call('folder',key='../').status_code,400)
                self.assertEqual(opened.call_count,3)


if __name__=="__main__":
    unittest.main()
