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
from source_probe import fingerprint
from archive import Archive, snapshot
from paper_ai import configure,cache_id,obtain



class LibraryTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="paperdesk-kb-")
        self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name)
        self.app=Archive(self.base)
        self.addCleanup(self.app.db.close)
        self.pdf=self.app.inbox/'unknown-name.pdf'
        self.label="Time-Aware Resource Allocation for Optical Transport Networks"
        with fitz.open() as d:
            p=d.new_page()
            p.insert_text((20,30),"JOURNAL OF LIGHTWAVE TECHNOLOGY, VOL. 44, NO. 4, APRIL 2026",fontsize=10)
            p.insert_textbox(fitz.Rect(20,52,530,130),self.label,fontsize=19)
            p.insert_textbox(fitz.Rect(20,155,520,390),
                    "Abstract: This synthetic test studies a scheduling strategy for optical transport networks. "
                    "It compares link capacity and latency constraints for multiple flows without claiming real measurements.\n"
                    "Index Terms: optical transport.\nI. INTRODUCTION\nThe local test only marker link-check-972 belongs to the text.",
                    fontsize=12)
            d.set_metadata(dict(title=self.label,subject='Journal of Lightwave Technology;2026;44;4;'))
            d.save(self.pdf)
        self.hash=fingerprint(self.pdf)

    def test_copy_monitor_dedup_search(self):
        ctx=patch('knowledge.obtain',return_value=[(dict(zh="光传送网的时间感知资源分配",topic="光网络",keywords=["时延"],summary="这是仅供自动测试的摘要。",models=["模拟接口"]), '')])
        with ctx as calls:
            self.app.scan(0)
            self.assertTrue(self.pdf.exists())
            self.app.scan(0)
            self.assertFalse(self.pdf.exists(),self.app.errors)
            path,raw=self.app.db.execute('SELECT path,info FROM records').fetchone()
            item=json.loads(raw)
            print('Mock',item['models'],item['topic'],item['zh'],item['page'])
            self.assertTrue(item['zh'] and item['summary'] and item['abstract'])
            self.assertIn('/JLT/2026/',path)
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
