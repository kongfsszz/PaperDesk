"""Offline inbox tests. Only generated documents and mock models are used."""
from pathlib import Path
import tempfile
import json
import os
import time
import shutil
import sqlite3
import unittest
from unittest.mock import patch
import fitz
import knowledge
import library_view
import paper_review
from providers import Problem
from source_probe import fingerprint
from archive import Archive, snapshot
from paper_ai import configure,cache_id,obtain



class LibraryTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="paperdesk-kb-")
        self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name).resolve()
        self.app=Archive(self.base)
        self.addCleanup(self.app.db.close)
        self.pdf=self.app.inbox/'unknown-name.pdf'
        self.label="A Sample Study of Reading Time Across Page Layouts"
        with fitz.open() as d:
            p=d.new_page()
            p.insert_text((20,30),"JOURNAL OF SAMPLE STUDIES, VOL. 44, NO. 4, APRIL 2026",fontsize=10)
            p.insert_textbox(fitz.Rect(20,52,530,130),self.label,fontsize=19)
            p.insert_textbox(fitz.Rect(20,155,520,390),
                    "Abstract: This synthetic test studies a reading task with different page layouts. "
                    "It compares reading time and completion rates across several layouts without claiming real measurements.\n"
                    "Index Terms: reading time.\nI. INTRODUCTION\nThe local test only marker link-check-972 belongs to the text.",
                    fontsize=12)
            d.set_metadata(dict(title=self.label,subject='Journal of Sample Studies;2026;44;4;'))
            d.save(self.pdf)
        self.hash=fingerprint(self.pdf)

    def test_copy_monitor_dedup_search(self):
        ctx=patch('knowledge.obtain',return_value=[(dict(zh="不同版式下的阅读用时",topic="阅读研究",keywords=["阅读用时"],summary="这是仅供自动测试的摘要。",models=["模拟接口"]), '')])
        with ctx as calls:
            self.app.scan(0)
            self.assertTrue(self.pdf.exists())
            self.app.scan(0)
            self.assertFalse(self.pdf.exists(),self.app.errors)
            path,raw=self.app.db.execute('SELECT path,info FROM records').fetchone()
            item=json.loads(raw)
            print('Mock',item['models'],item['topic'],item['zh'],item['page'])
            self.assertTrue(item['zh'] and item['summary'] and item['abstract'])
            self.assertIn('/Journal of Sample Studies/2026/',path)
            self.assertIn(item['zh'].replace(':',' - '),path)
            self.assertEqual(fingerprint(self.base/path),self.hash)
            self.assertEqual(next(knowledge.search("link-check-972",dbpath=self.app.state/'目录.sqlite3'))['page'],1)
            self.assertTrue((self.app.state/'全文/pages-0.js').exists())
            from research import dispatch
            result=dispatch({'op':'card','rid':1},self.app.state)
            self.assertEqual(result['paper']['indexed'],1)
            self.assertEqual(result['paper']['zh'],item['zh'])
            shutil.copyfile(self.base/path,self.pdf)
            self.app.scan(0);self.app.scan(0)
            self.assertEqual(calls.call_count,1)
            self.assertTrue(any((self.base/'重复下载').glob('*.pdf')))
            self.assertEqual(self.app.db.execute("SELECT count(*) FROM pages").fetchone()[0],1)
            self.assertEqual(dispatch({'op':'overview'},self.app.state)['papers'],1)
    def test_error_preserves_original(self):
        with patch('knowledge.obtain',return_value=[(None,'测试离线')]):
            self.app.scan(0);self.app.scan(0)
            self.assertTrue(self.pdf.exists())
            self.assertIn('待重试',self.app.errors[self.pdf.name])
            self.assertEqual(fingerprint(self.pdf),self.hash)
            self.assertFalse(list((self.base/'论文库').rglob("*.pdf")))

    def test_inbox_supplement_and_copy_recovery(self):
        def receive():
            self.app.scan(0);self.app.scan(0);self.app.pulse(True)
        def library(op,**kwargs):
            return library_view.dispatch(self.app.state,dict(op=op,**kwargs))[0]
        with patch('knowledge.obtain',return_value=[(dict(zh='阅读方式研究',topic='阅读研究',summary='',keywords=[]),'')]) as ai:
            receive()
            path=self.base/self.app.db.execute('SELECT path FROM records WHERE id=1').fetchone()[0]
            name='Example_Supplementary_Information.pdf'
            supplement=self.app.inbox/name
            with fitz.open() as doc:
                page=doc.new_page()
                page.insert_textbox(fitz.Rect(30,30,520,460),'Supplementary Information\n'+self.label+'\nTable 1. Example only.',fontsize=12)
                doc.save(supplement)
            source=supplement.read_bytes()
            receive()
            self.assertTrue(library('health')['health']['errors'][0]['supplement'])
            self.assertEqual(library('inbox-preview',name=name),source)
            self.assertEqual(library('inbox-path',name=name)['path'],str(supplement))
            issue=library('health')['health']['errors'][0]
            pref=dict(name=name,key=issue['reminderKey'])
            library('reminder',**pref,muted=True)
            receive()
            health=library('health')['health']
            self.assertEqual((health['waiting'],health['errors']),(0,[]))
            self.assertEqual(health['mutedInbox'][0]['name'],name)
            self.assertEqual(supplement.read_bytes(),source)
            library('reminder',**pref,muted=False)
            receive()
            self.assertEqual(library('health')['health']['waiting'],1)
            library('reminder',**pref,muted=True)
            changed=supplement.stat().st_mtime_ns+2_000_000_000
            os.utime(supplement,ns=(changed,changed))
            receive()
            self.assertEqual(library('health')['health']['errors'][0]['name'],name)
            with self.assertRaises(Problem):library('reminder',**pref,muted=True)
            with self.assertRaises(Problem):library('inbox-preview',name='../example.pdf')
            with patch('explorer_window.show') as show:
                library('inbox-show',name=name)
                show.assert_called_once_with(supplement,select=True)
            plan=library('supplement-check',name=name)
            self.assertEqual(plan['id'],1)
            with self.assertRaises(Problem):library('supplement-attach',**plan)
            with self.assertRaises(Problem):library('supplement-attach',**dict(plan,digest='expired',confirm=True))
            self.assertEqual(supplement.read_bytes(),source)
            result=library('supplement-attach',confirm=True,**plan)
            self.assertEqual((self.base/result['path']).parent,path.parent/'补充材料')
            self.assertFalse(supplement.exists())
            self.assertEqual(library('supplement-open',rid=1,digest=plan['digest']),source)
            self.assertEqual(library('supplement-path',rid=1,digest=plan['digest'])['path'],str(self.base/result['path']))
            with self.assertRaises(Problem):library('supplement-path',rid=1,digest='stale')
            with patch('explorer_window.show') as show:
                with self.assertRaises(Problem):library('supplement-show',rid=1,digest='changed')
                with self.assertRaises(Problem):library('show-original',rid=True)
                with self.assertRaises(Problem):library('show-original',path=str(path))
                show.assert_not_called()
                library('supplement-show',rid=1,digest=plan['digest'])
                show.assert_called_once_with(self.base/result['path'],select=True)
            self.assertEqual(len(library('catalog')['rows']),1)
            shutil.copyfile(path,self.pdf)
            receive()
            self.assertFalse(self.app.errors)
            ai.assert_called_once()
        plan=library('copy-check',id=2)
        self.assertEqual(plan['keepId'],1)
        copy=self.base/plan['path']
        with patch('explorer_window.show') as show:
            self.assertEqual(library('original-path',rid=1,path=str(copy))['path'],str(path))
            self.assertEqual(library('original-path',rid=2)['path'],str(copy))
            with self.assertRaises(Problem):library('original-path',rid=False)
            library('show-original',rid=1,path=str(copy))
            show.assert_called_once_with(path,select=True)
            show.reset_mock()
            library('show-original',rid=2)
            show.assert_called_once_with(copy,select=True)
        with self.assertRaises(Problem):library('copy-check',id=1)
        with self.assertRaises(Problem):library('copy-trash',**plan)
        path.rename(self.pdf)
        try:
            with self.assertRaises(Problem):library('show-original',rid=1)
            with self.assertRaises(Problem):library('copy-trash',**plan,confirmation='删除副本 2')
            self.assertEqual(fingerprint(copy),self.hash)
        finally:self.pdf.rename(path)
        trashed=library('copy-trash',**plan,confirmation='删除副本 2')
        self.assertFalse(copy.exists())
        self.assertTrue((self.base/trashed['path']).is_file())
        with self.assertRaises(Problem):library('show-original',rid=2)
        self.assertEqual(fingerprint(path),self.hash)
        self.assertEqual(len(library('catalog')['rows']),1)
        deleted=next(item for item in paper_review.queue(self.app.state)['rows'] if item['deleted'])
        paper_review.handle(self.app.state,dict(op='restore',id=2,rev=deleted['rev'],confirmation='还原 2'))
        self.assertEqual(fingerprint(copy),self.hash)
        self.assertEqual(fingerprint(path),self.hash)
        self.assertEqual(library('supplement-open',rid=1,digest=result['digest']),source)
        self.assertEqual(len(library('catalog')['rows']),2)
    def test_non_paper(self):
        dest=self.pdf.with_name('报销申请表.pdf')
        self.pdf.rename(dest)
        with patch('knowledge.obtain') as api:
            self.app.scan(0);self.app.scan(0)
            api.assert_not_called()
            self.assertTrue(dest.exists())
    def test_partial_download(self):
        (self.app.inbox/'unknown-name.pdf.part').write_bytes(b'x')
        with patch('knowledge.obtain') as api:
            self.app.scan(0);self.app.scan(0)
            api.assert_not_called()
            self.assertTrue(self.pdf.exists())

if __name__=="__main__": unittest.main()
