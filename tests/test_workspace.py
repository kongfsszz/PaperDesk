"""Notes, evidence, projects and snapshot round trips with disposable, synthetic papers."""
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from archive import Archive
from providers import Problem
import research
import snapshots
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
            self.assertEqual(snapshots.check(snapshots.create(self.state))['fragments'],1)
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

    def test_full_preservation(self):
        m=research.dispatch(dict(op='values',rid=1,unit='ms'),self.state)['hits'][0]['measures'][0]
        research.dispatch(dict(op='review',mid=m['mid'],key=m['key'],verdict='已核',note='fixture'),self.state)
        pid=self.op('create',title='文稿')['project']
        k=self.op('save',project=pid,body='想法')['entry']
        self.op('attach',project=pid,id=k['id'],rev=1,source=dict(rid=1,page=1,quote='42 ms'))
        self.op('save',rid=1,page=1,body='笔记')
        (self.state/'private.txt').write_text('fixture-secret',encoding='utf-8')
        path=snapshots.create(self.state)
        meta=snapshots.check(path)
        self.assertEqual([meta[x] for x in ('papers','projects','fragments','notes','reviews')],[3,1,1,1,1])
        self.assertNotIn('运行数据/private.txt',meta['files'])
        self.op('save',rid=1,page=0,body='备份后新增')
        copy=snapshots.restore(self.state,path)
        self.assertTrue((copy/'启动恢复副本.cmd').is_file())
        self.assertEqual((self.root/'论文库/example-1.pdf').read_bytes(),(copy/'论文库/example-1.pdf').read_bytes())
        self.assertEqual(len(self.op('entries',rid=1)['entries']),2)
        self.state=copy/'运行数据'
        self.assertEqual(len(self.op('entries',rid=1)['entries']),1)
        self.assertEqual(self.op('entries',project=pid)['entries'][0]['refs'][0]['quote'],'42 ms')
        self.assertEqual(len(self.op('history',project=pid,id=k['id'])['history']),1)
        verified=research.dispatch(dict(op='values',rid=1,verdict='已核'),self.state)
        self.assertTrue(verified['hits'])

    def test_reject_bad_snapshots(self):
        original=snapshots.create(self.state)
        with zipfile.ZipFile(original) as z:
            files={k:z.read(k) for k in z.namelist()}
        for unsafe in ['../outside.pdf','论文库/../bad.pdf','论文库/bad.cmd','运行数据/secret.txt',None]:
            bad=self.root/'broken.zip'
            meta=json.loads(files['manifest.json'])
            if unsafe:
                meta['files'][unsafe]=''
            else:
                meta['files']['运行数据/目录.sqlite3']='wrong'
            with zipfile.ZipFile(bad,'w') as z:
                for k,data in files.items():
                    z.writestr(k,json.dumps(meta) if k=='manifest.json' else data)
                if unsafe:z.writestr(unsafe,b'')
            with self.assertRaises(Problem):snapshots.restore(self.state,bad)
            self.assertFalse(list((self.root/'恢复副本').iterdir()))
        with self.assertRaises(Problem):
            snapshots.Manager(self.state).handle(dict(op='restore',name=original.name))
        self.assertTrue(snapshots.check(original))

    def test_modified_files_are_not_backed_up(self):
        (self.root/'论文库/example-1.pdf').write_bytes(b'changed fixture')
        with self.assertRaises(Problem):snapshots.create(self.state)
        self.assertFalse(list((self.root/'本地备份').iterdir()))
