"""Notes, evidence and projects with disposable, synthetic papers."""
from pathlib import Path
import tempfile
import unittest

from archive import Archive
from providers import Problem
import research
from test_review import seed
import workspace


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        seed(self.root)
        self.state=self.root/'运行数据'
        app=Archive(self.root)
        try:
            with app.db as db:
                db.execute("UPDATE records SET info=json_set(info,'$.status','已归档') WHERE id=1")
            app.export()
        finally:
            app.db.close()

    def op(self,op,**data):
        return workspace.dispatch(self.state,dict(op=op,**data))

    def test_first_launch_without_papers(self):
        (self.root/'empty').mkdir()
        app=Archive(self.root/'empty')
        try:
            app.export()
            self.state=app.state
            self.assertEqual(self.op('catalog'),dict(papers=[],projects=[]))
            pid=self.op('create',title='第一篇')['project']
            self.op('save',project=pid,body='从零开始')
            self.assertEqual(self.op('match',text='New reading study')['claims'][0]['hits'],[])
            self.assertEqual(len(self.op('entries',project=pid)['entries']),1)
            self.assertFalse((app.state.parent/'本地备份').exists())
        finally:
            app.db.close()

    def test_notes_and_preview(self):
        self.assertEqual([d['id'] for d in self.op('catalog')['papers']],[1])
        for page in [1,1,0]:
            self.op('save',rid=1,page=page,body='本地笔记')
        self.assertEqual(sorted(x['page'] for x in self.op('entries',rid=1)['entries']),[0,1,1])
        self.assertEqual(self.op('catalog')['papers'][0]['notes'],3)
        self.assertTrue(workspace.preview(self.state,dict(rid=1,page=1)).startswith(b'\x89PNG'))
        for rid,n in [(1,2),(1,-1),(2,1)]:
            with self.assertRaises(Problem):
                self.op('save',rid=rid,page=n,body='越界')

    def test_owners_and_revisions(self):
        a,b=[self.op('create',title=k)['project'] for k in ('稿件甲','稿件乙')]
        first=self.op('save',project=a,body='初稿',kind='句子')['entry']
        k=dict(project=a,id=first['id'],rev=1)
        self.op('save',body='终稿',kind='段落',**k)
        with self.assertRaises(Problem):self.op('save',body='旧窗口',**k)
        with self.assertRaises(Problem):self.op('trash',project=b,id=k['id'],rev=2)
        self.assertFalse(self.op('entries',project=b)['entries'])
        self.assertEqual(self.op('history',**k)['history'][0]['body'],'初稿')
        k['rev']=2
        self.assertEqual(self.op('revert',**k,version=1)['entry']['body'],'初稿')
        k['rev']=3
        self.assertTrue(self.op('trash',**k)['entry']['deleted'])
        k['rev']=4
        self.assertFalse(self.op('restore',**k)['entry']['deleted'])
        self.op('archive',project=a,archived=True)
        with self.assertRaises(Problem):self.op('save',project=a,body='禁止写入')
        self.op('archive',project=a,archived=False)
        self.op('rename',project=a,title='改名')
        self.assertEqual(self.op('entries',project=a)['entries'][0]['body'],'初稿')

    def test_sentences_units_and_quotes(self):
        rows=self.op('match',text='测得延迟是 42 毫秒。测得延迟是 42 秒。The delay was 98 ms. zzzzzzz.')['claims']
        self.assertEqual(len(rows),4)
        source=rows[0]['hits'][0]
        self.assertEqual((source['rid'],source['page'],source['missing'],source['units']),(1,1,[],[]))
        self.assertIn('42 ms',source['quote'])
        self.assertIn('42 s',rows[1]['hits'][0]['units'])
        self.assertIn('98',rows[2]['hits'][0]['missing'])
        self.assertEqual(rows[3]['hits'],[])
        project=self.op('create',title='文稿')['project']
        item=self.op('save',project=project,body='测试段落',kind='段落')['entry']
        key=dict(id=item['id'],rev=1,project=project)
        with self.assertRaises(Problem):self.op('attach',source=dict(source,quote='fabricated'),**key)
        ref=self.op('attach',source=dict(source,title='tampered'),**key)['entry']['refs'][0]
        self.assertEqual(ref['title'],'Test reading study')
        self.assertIn(ref['quote'],self.op('page',rid=1,page=1)['text'])
        key['rev']=2
        with self.assertRaises(Problem):self.op('attach',source=source,**key)
        self.assertFalse(self.op('detach',index=0,**key)['entry']['refs'])
        key['rev']=3
        (self.root/'论文库/example-1.pdf').write_bytes(b'changed')
        with self.assertRaises(ValueError):self.op('attach',source=source,**key)
