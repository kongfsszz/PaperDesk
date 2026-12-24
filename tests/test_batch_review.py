"""Batch review uses only temporary folders, synthetic records and offline models."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from duplicate_review import records
from providers import Problem
from review_assist import ReviewJobs
from test_review import seed


class BatchTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).resolve()
        seed(root)
        self.state = root/'运行数据'
        self.queue = ReviewJobs(self.state)
        self.release = threading.Event()
        self.started = threading.Event()
        self.calls = []

    def items(self):
        with closing(sqlite3.connect(self.state/'目录.sqlite3')) as db:
            return [[k, d['rev'], None] for k, d in sorted(records(db).items())]

    def submit(self, items, **extra):
        self.queue.submit_batch(dict(dict(items=items, revision=0, confirm=True), **extra))

    def worker(self, state, query, progress):
        self.calls.append(query['id'])
        progress('reviewing')
        self.started.set()
        self.release.wait(4)
        return dict(reason=query['title'], suggestions=[], warnings=[], records=[])

    def finish(self):
        self.release.set()
        deadline = time.monotonic()+5
        while self.queue.active():
            self.assertLess(time.monotonic(), deadline)
            time.sleep(.01)

    def test_mute_hides_from_batch_without_changing_review(self):
        from library_view import dispatch
        from paper_review import queue
        items=self.items()
        row=next(d for d in queue(self.state)['rows'] if d['id']==1)
        prefs=dict(op='reminder',rid=1,key=row['reminderKey'],muted=True)
        with self.assertRaises(Problem):dispatch(self.state,dict(prefs,key='stale'))
        dispatch(self.state,prefs)
        after=next(d for d in queue(self.state)['rows'] if d['id']==1)
        self.assertTrue(after['muted'])
        self.assertEqual(after['rev'],row['rev'])
        self.assertEqual(after['status'],'待确认')
        self.assertEqual(self.items(),items)
        with patch('review_assist.inspect_pending',side_effect=self.worker):
            self.submit(items)
            self.finish()
            self.assertEqual(self.calls,[2,3])
            dispatch(self.state,dict(prefs,muted=False))
            self.submit(items)
            self.finish()
            self.assertEqual(self.calls,[2,3,1])

    def test_large_batch_reentry_and_poll(self):
        with closing(sqlite3.connect(self.state/'目录.sqlite3')) as db, db:
            for n in range(4, 98):
                db.execute("INSERT INTO records SELECT ?,digest,path,info,0 FROM records WHERE id=1",(n,))
        items = self.items()
        with patch('review_assist.inspect_pending', side_effect=self.worker):
            try:
                self.submit(items+[items[0]])
                self.assertTrue(self.started.wait(3))
                self.submit(items)
                state = self.queue.snapshot()
                self.assertEqual(len(state['jobs']),97)
                self.assertEqual(state['batch']['skipped'],1)
                self.assertEqual(state['jobs'][-1]['ahead'],96)
            finally:
                self.finish()
            state = self.queue.snapshot()
            self.assertEqual(self.calls,list(range(1,98)))
            self.assertEqual(state['batch']['finished'],97)
            self.assertTrue(all(j['result']['reason'] for j in state['jobs']))
            with self.assertRaises(Problem):
                self.submit(items)
            self.queue.forget(3)
            delta = self.queue.snapshot(state['version'],compact=True)
            self.assertTrue(all('result' not in j and j['reuseResult'] for j in delta['jobs']))
            self.assertEqual(len(self.queue.snapshot()['jobs']),96)

    def test_stop_queued_but_keep_inflight_and_individual_jobs(self):
        items = self.items()
        with patch('review_assist.inspect_pending',side_effect=self.worker):
            try:
                self.submit(items[:2])
                self.assertTrue(self.started.wait(3))
                self.queue.submit(dict(id=3,rev=items[2][1],mode='ai',type='published',revision=0,
                                       confirm=True,title='Reading',doi=''))
                number = self.queue.snapshot()['batch']['number']
                with self.assertRaises(Problem):
                    self.queue.stop_batch(number+1)
                self.queue.stop_batch(number)
            finally:
                self.finish()
            self.assertEqual(self.calls,[1,3])
            self.assertEqual(self.queue.snapshot()['batch']['stopped'],1)
            self.submit(items)
            self.finish()
            self.assertEqual(self.calls,[1,3,2])

    def test_stop_active_preserves_completed_and_discards_late_reply(self):
        items=self.items()
        def worker(state, query, progress):
            if query['id']==1:
                self.calls.append(1)
                return dict(reason='Finished')
            return self.worker(state, query, progress)
        with patch('review_assist.inspect_pending', side_effect=worker):
            try:
                self.submit(items[:2])
                self.assertTrue(self.started.wait(3))
                self.queue.submit(dict(id=3,rev=items[2][1],mode='ai',type='published',revision=0,
                                       confirm=True,title='Reading',doi=''))
                number=self.queue.snapshot()['batch']['number']
                self.queue.stop_batch(number,include_active=True)
                self.assertTrue(self.queue.batch_cancel.is_set())
                self.assertEqual(self.queue.snapshot()['batch']['stopped'],1)
                self.assertEqual([j['id'] for j in self.queue.snapshot()['jobs']],[1,3])
            finally:
                self.finish()
            self.assertEqual(self.queue.snapshot()['batch']['finished'],1)
            self.assertEqual(self.queue.snapshot()['jobs'][0]['result']['reason'],'Finished')
            self.submit(items)
            self.finish()
            self.assertFalse(self.queue.batch_cancel.is_set())
            self.assertEqual(self.calls,[1,2,3,2])

    def test_codex_interrupt_only_targets_this_turn(self):
        from codex_link import LocalCodex
        from unittest.mock import Mock
        client=LocalCodex()
        client.tmp=Mock()
        client.account=Mock()
        cancel=threading.Event()
        def reply(name, args, timeout):
            if name=='thread/start':return {'thread':{'id':'example-thread'}}
            if name=='turn/start':
                cancel.set()
                return {'turn':{'id':'example-turn'}}
            return {}
        client.call=Mock(side_effect=reply)
        with self.assertRaises(Problem):
            client.ask('text',cancel=cancel)
        client.call.assert_called_with('turn/interrupt',
                                       {'threadId':'example-thread','turnId':'example-turn'},3)

    def test_excludes_changed_private_and_nonpending(self):
        with closing(sqlite3.connect(self.state/'目录.sqlite3')) as db, db:
            row = json.loads(db.execute("SELECT info FROM records WHERE id=1").fetchone()[0])
            for n,change in enumerate([dict(manuscript=True),dict(venue='稿件'),dict(title='个人简历'),
                                       dict(status='已归档'),dict(status='重复下载')],4):
                db.execute('INSERT INTO records SELECT ?,digest,path,?,0 FROM records WHERE id=1',
                           (n,json.dumps(dict(row,**change))))
            db.execute('INSERT INTO records SELECT 9,digest,path,info,2 FROM records WHERE id=1')
        items = self.items()
        items[1][1]='changed'
        with patch('review_assist.inspect_pending',side_effect=self.worker):
            for args in ({'confirm':False},{'revision':100}):
                with self.assertRaises(Problem):
                    self.submit(items,**args)
            self.release.set()
            self.submit(items)
            self.finish()
            self.assertEqual(self.calls,[1,3])
            self.assertEqual(self.queue.snapshot()['batch']['skipped'],7)

    @patch('review_assist.public_records',return_value=[])
    @patch('review_assist.invoke')
    def test_failure_isolation_and_retry(self, model, lookup):
        items = self.items()
        ok = dict(reply=json.dumps(dict(reason='Check page one.')),model='offline')
        model.side_effect=[ok,Problem('Model temporarily unavailable'),ok,ok]
        self.submit(items)
        self.finish()
        state = self.queue.snapshot()
        self.assertEqual([j['phase'] for j in state['jobs']],['done','partial','done'])
        self.assertEqual(state['batch']['issues'],1)
        with self.assertRaises(Problem):
            self.submit(items)
        items[1][2]=state['jobs'][1]['number']
        self.submit(items)
        self.finish()
        self.assertEqual(model.call_count,4)
        self.assertEqual(lookup.call_count,4)
        self.assertTrue(all(j['phase']=='done' for j in self.queue.snapshot()['jobs']))
        self.assertEqual([i[:2] for i in self.items()],[i[:2] for i in items])

    @patch('review_assist.public_records')
    @patch('review_assist.invoke')
    @patch('review_assist.excerpts',return_value={1:'内部资料'})
    def test_sensitive_excerpt_never_leaves_device(self, excerpts, model, lookup):
        self.submit(self.items()[:1])
        self.finish()
        self.assertEqual(self.queue.snapshot()['jobs'][0]['phase'],'error')
        model.assert_not_called()
        lookup.assert_not_called()
