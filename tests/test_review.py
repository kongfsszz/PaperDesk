"""All writes go to temporary libraries. Never use the user's real papers for destructive testing."""
import json
import os
import tempfile
import threading
import time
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

    @patch('review_assist.public_records', return_value=[])
    @patch('review_assist.invoke')
    def test_review_queue(self,invoke,lookup):
        from review_assist import ReviewJobs
        jobs=ReviewJobs(self.state)
        requests=[dict(id=n,rev=self.row(n)['rev'],title=f'Study {n}',doi='',mode='ai',revision=0,
                       confirm=True,type='published') for n in (1,2,3)]
        entered,release=threading.Event(),threading.Event()
        def reply(profile,key,text,cancel=None):
            self.assertIsNone(cancel)  # Single reviews are independent of batch cancellation.
            title=json.loads(text.splitlines()[-1])['paper']['title']
            if title=='Study 1':
                entered.set()
                release.wait(4)
            return dict(reply=json.dumps(dict(reason=title)),model='fixture')
        invoke.side_effect=reply
        def wait_for(predicate):
            deadline=time.monotonic()+4
            while not predicate():
                self.assertLess(time.monotonic(),deadline)
                time.sleep(.01)
        try:
            with research._ai:
                jobs.submit(requests[0])
                wait_for(lambda:jobs.snapshot()['jobs'][0]['phase']=='waiting')
                self.assertFalse(invoke.called)
            self.assertTrue(entered.wait(3))
            jobs.submit(requests[1])
            jobs.submit(requests[0])
            jobs.submit(requests[1])
            jobs.submit(requests[2])
            jobs.forget(3)
            state=jobs.snapshot()
            self.assertEqual([(j['phase'],j['ahead']) for j in state['jobs']],[('reviewing',0),('queued',1)])
            self.assertNotIn('jobs',jobs.snapshot(state['version']))
        finally:
            release.set()
            wait_for(lambda:not jobs.active())
        jobs.submit(requests[0])  # Stale tab resubmitting a finished request.
        results=jobs.snapshot()['jobs']
        self.assertEqual([(j['id'],j['result']['reason']) for j in results],[(1,'Study 1'),(2,'Study 2')])
        self.assertEqual((invoke.call_count,lookup.call_count),(2,2))
        self.assertEqual(self.row(1)['rev'],self.live['rev'])
        self.assertEqual(self.src.read_bytes(),self.raw)
        jobs.forget(1)
        self.assertEqual([j['id'] for j in jobs.snapshot()['jobs']],[2])

    @patch('review_assist.invoke')
    @patch('citations.requests.Session')
    def test_assistance_preview(self,session,invoke):
        args=dict(title=self.live['title'],doi='',mode='ai',revision=0,confirm=True)
        for change in (dict(confirm=False),dict(type='draft'),dict(revision=8)):
            with self.assertRaises(Problem):self.op('assist',**dict(args,**change))
        session.assert_not_called()
        invoke.assert_not_called()
        with patch('explorer_window.show') as start:
            self.op('folder')
            start.assert_called_once_with(self.src,select=True)
        get=session.return_value.__enter__.return_value.get
        resp=get.return_value
        resp.status_code=200
        record={'DOI':'10.9999/fixture','title':[self.live['title']],'container-title':['Example Journal'],
                'published':{'date-parts':[[2024]]},'type':'journal-article'}
        other=dict(record,DOI='10.9999/unrelated',title=['Another document'])
        resp.json.return_value={'message':{'items':[other,record]}}
        lookup=self.op('assist',**dict(args,mode='lookup'))
        invoke.assert_not_called()
        self.assertEqual(get.call_args.kwargs['params'],{'query.title':self.live['title'],'rows':3})
        self.assertEqual(lookup['match'],record['DOI'])
        self.assertEqual(lookup['records'][0]['venue'],'Example Journal')
        page='Example Journal 2024. Abstract: This exercise compares reading habits across several classes. Keywords: reading.'
        with sqlite3.connect(self.state/'目录.sqlite3') as db:
            db.execute('UPDATE pages SET text=? WHERE record=1 AND page=1',(page,))
        db.close()
        response=dict(reason='核对文件首页的刊期。',topic='阅读教学',zh='阅读研究',
            fields=[dict(field='venue',value='Fake Journal',page=1,quote='Fake Journal 2024'),
                    dict(field='year',value='2024',page=1,quote='Example Journal 2024'),
                    dict(field='doi',value='10.9999/bogus',page=42,quote='DOI 10.9999/bogus')],
            abstract=dict(page=1,start='This exercise compares',end='several classes.'))
        invoke.return_value=dict(reply=json.dumps(response),model='fixture')
        preview=self.op('assist',**args)
        self.assertNotIn(self.src.name,invoke.call_args.args[2])
        values={e['field']:e['value'] for e in preview['suggestions']}
        self.assertEqual(values,dict(topic='阅读教学',zh='阅读研究',year='2024',
            abstract='This exercise compares reading habits across several classes.'))
        self.assertEqual(self.row(1)['rev'],self.live['rev'])
        self.assertEqual(self.src.read_bytes(),self.raw)
        resp.json.return_value={'message':{'items':[record,dict(record,DOI='10.9999/second')]}}
        invoke.return_value=dict(reply='unusable',model='fixture')
        result=self.op('assist',**args)
        self.assertNotIn('match',result)
        self.assertEqual(len(result['warnings']),2)
        resp.json.return_value={'message':other}
        lookup=self.op('assist',**dict(args,mode='lookup',doi=other['DOI']))
        self.assertNotIn('match',lookup)
        self.assertEqual(get.call_args.kwargs['params'],{})
        count=session.call_count
        self.op('save',choice=self.choice)
        with self.assertRaises(Problem):self.op('assist',**args)
        self.assertEqual(count,session.call_count)

if __name__=='__main__':unittest.main()
