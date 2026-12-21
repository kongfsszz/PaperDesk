"""All writes go to temporary libraries. Never use the user's real papers for destructive testing."""
import json
import os
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
import fitz
import sqlite3
import hashlib
from archive import Archive,catalog_write
import knowledge
import research
import paper_review as rv
from providers import Problem

def seed(root):
    a=Archive(root)
    for rid in (1,2,3):
        path=a.root/'论文库'/f'example-{rid}.pdf'
        with fitz.open() as f:
            p=f.new_page()
            p.insert_text((54,52),'Test reading study',fontsize=14)
            p.insert_textbox(fitz.Rect(50,80,550,760),'We propose a new reading exercise. The results show a delay of 42 ms. ' * 22,fontsize=10)
            if rid==3:p.draw_rect(fitz.Rect(100,665,226,742),color=(.4,.1,.5),fill=(.4,.2,.8))
            f.set_metadata({'subject':str(rid)})
            f.save(str(path))
        info=dict(title='Test reading study',zh='测试阅读研究',topic='阅读研究',venue='',year='',source='本地',
              original=path.name,kind='PDF',pages=1,date='2025-02-01',abstract='We propose a new reading exercise.',page=1,
              status='待确认',reason='刊会待核、年份待核',basis='测试',keywords=[],tags=['阅读研究'])
        with a.db:
            a.db.execute('INSERT INTO records VALUES(?,?,?,?,0)',(rid,hashlib.sha256(path.read_bytes()).hexdigest(),path.relative_to(root).as_posix(),json.dumps(info,ensure_ascii=False)))
        knowledge.link_pages(a,rid,path,info)
    a.export()
    a.db.close()

class ReviewTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.state=self.root/'运行数据'
        seed(self.root)
        self.src=self.root/'论文库'/'example-1.pdf'
        self.raw=self.src.read_bytes()
        self.live=self.row(1)
        self.choice=dict(type='published',zh='人工校对题名',title='Test reading study',venue='Sample Journal',year='2024',doi='',
                         abstract=self.live['abstract'],page='1',checked=True,evidence='首页核对')

    def row(self,n):
        return next(d for d in rv.queue(self.state)['rows'] if d['id']==n)

    def op(self,op,**kw):
        return rv.handle(self.state,{'op':op,'rev':self.live['rev'],'id':1,**kw})

    def test_compare_and_preview(self):
        q=rv.queue(self.state,True)
        self.assertEqual([p['level'] for p in q['pairs']],[1,2,2])
        self.assertEqual(q['pairs'][1]['visual']['diff'],[1])
        self.assertEqual(rv.preview(self.state,dict(id=1,page=1,rev=self.live['rev']))[:4],b'\x89PNG')

    def test_confirm(self):
        old=research.dispatch({'op':'values','rid':1},self.state)['hits'][0]
        r=self.op('save',choice=self.choice)
        self.assertIn('/Sample Journal/2024/',r['path'])
        new=self.root/r['path']
        self.assertFalse(self.src.exists())
        self.assertEqual(new.read_bytes(),self.raw)
        self.assertEqual(self.row(1)['status'],'已归档')
        self.assertEqual(research.dispatch({'op':'card','rid':1},self.state)['paper']['venue'],'Sample Journal')
        self.assertEqual(research.dispatch({'op':'values','rid':1},self.state)['hits'][0]['sid'],old['sid'])
        with self.assertRaises(Problem):self.op('trash',confirmation='删除 1',links=0)

    def test_delete_restore(self):
        self.assertEqual(self.op('prepare')['count'],0)
        with self.assertRaises(Problem):self.op('trash',confirmation='删除 2',links=0)
        with self.assertRaises(Problem):self.op('trash',confirmation='删除 1',links=1)
        r=self.op('trash',confirmation='删除 1',links=0)
        self.assertFalse(self.src.exists())
        self.assertTrue((self.root/'论文库/example-2.pdf').exists())
        self.assertEqual((self.root/r['path']).read_bytes(),self.raw)
        self.assertEqual(research.dispatch({'op':'overview'},self.state)['papers'],2)
        self.assertEqual(len(list(knowledge.search('new reading exercise',dbpath=self.state/'目录.sqlite3'))),2)
        self.live=self.row(1)
        self.assertTrue(self.live['deleted'])
        self.src.write_bytes(b'somebody else')
        with self.assertRaises(Problem):self.op('restore',confirmation='还原 1')
        self.assertEqual(self.src.read_bytes(),b'somebody else')
        self.src.unlink()
        self.op('restore',confirmation='还原 1')
        self.assertEqual(self.src.read_bytes(),self.raw)
        self.assertEqual(self.row(1)['status'],'待确认')
        self.assertEqual(research.dispatch({'op':'overview'},self.state)['papers'],3)
        self.assertEqual(len(list(knowledge.search('new reading exercise',dbpath=self.state/'目录.sqlite3'))),3)

    def test_failure_rolls_back(self):
        original=rv.fingerprint
        def fail_check_after_move(path):
            if path.name!=self.src.name and not self.src.exists() and not getattr(fail_check_after_move,'done',False):
                fail_check_after_move.done=True
                raise OSError('failed post-move verification')
            return original(path)
        with patch('paper_review.fingerprint',side_effect=fail_check_after_move):
            with self.assertRaises(Problem): self.op('save',choice=self.choice)
        self.assertTrue(fail_check_after_move.done)
        self.assertEqual(self.src.read_bytes(),self.raw)
        self.assertEqual(self.row(1)['rev'],self.live['rev'])

    def test_checks(self):
        for change in [dict(checked=False),dict(year=''),dict(page='42'),dict(venue=''),dict(doi='guess')]:
            with self.assertRaises(Problem):self.op('save',choice=dict(self.choice,**change))
        with catalog_write(self.root):
            with self.assertRaises(Problem):self.op('save',choice=self.choice)
        self.src.write_bytes(b'local edit')
        with self.assertRaises(Problem):self.op('trash',links=0,confirmation='删除 1')
        self.assertEqual(self.src.read_bytes(),b'local edit')

    def test_draft(self):
        r=self.op('save',choice=dict(self.choice,type='draft',year='',venue=''))
        self.assertIn('/稿件/未发表/',r['path'])
        self.assertEqual(self.row(1)['year'],'')

if __name__=='__main__':unittest.main()
