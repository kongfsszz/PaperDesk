"""Exercise local manuscript sync using synthetic projects only."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import chatvault_link as link
import workspace


def fixture(folder):
    p=folder/'memory.sqlite'
    with closing(sqlite3.connect(p)) as db,db:
        db.executescript("""
          CREATE TABLE auto_config(k TEXT PRIMARY KEY,value TEXT);
          CREATE TABLE projects(id TEXT PRIMARY KEY,name TEXT,root TEXT,mode TEXT);
          CREATE TABLE tasks(pid TEXT,task TEXT);
          CREATE TABLE versions(pid TEXT,task TEXT,v INTEGER,stamp TEXT,doc TEXT);
        """)
        db.execute("INSERT INTO auto_config VALUES('settings',?)",(json.dumps({'enabled':True}),))
        for key,title,mode in (('a','阅读体验论文','auto'),('b','New project 1','auto'),
                               ('c','阅读论文汇报','auto'),('d','练习稿件','manual')):
            db.execute('INSERT INTO projects VALUES(?,?,?,?)',(key,title,'示例目录/'+key,mode))
            db.execute('INSERT INTO tasks VALUES(?,?)',(key,'主任务'))
            doc=dict(progress='在 Overleaf 修订初稿',next='检查脚注',files='story.tex',
                     decisions=['私密决定'],attempts='不应读取')
            db.execute('INSERT INTO versions VALUES(?,?,?,?,?)',(key,'主任务',1,'2025-09-12T08:00:00Z',json.dumps(doc)))
    return p


class VaultTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state=Path(tmp.name).resolve()
        self.path=fixture(self.state)
        folder=patch.object(link,'home',return_value=self.state)
        folder.start()
        self.addCleanup(folder.stop)

    def amend(self):
        with closing(sqlite3.connect(self.path)) as db,db:
            doc=dict(progress='已修改引言',next='整理文献',files='story.tex')
            db.execute('INSERT INTO versions VALUES(?,?,?,?,?)',('a','主任务',2,'2025-09-13T09:00:00Z',json.dumps(doc)))

    def test_read_only_and_idempotent(self):
        state=self.state
        with patch.object(link,'_read') as read:
            self.assertFalse(link.sync(state)['enabled'])
            read.assert_not_called()
        before=hashlib.sha256(self.path.read_bytes()).digest()
        d=link.sync(state,dict(op='vault-toggle',enabled=True))
        self.assertEqual([r['title'] for r in d['projects']],['阅读体验论文'])
        self.assertEqual([r['title'] for r in d['candidates']],['New project 1'])
        self.assertNotIn('私密决定',str(d))
        self.assertNotIn('不应读取',str(d))
        self.assertEqual(d,link.sync(state))
        self.assertEqual(before,hashlib.sha256(self.path.read_bytes()).digest())
        pid=d['projects'][0]['id']
        workspace.dispatch(state,dict(op='rename',project=pid,title='自定标题'))
        workspace.dispatch(state,dict(op='save',project=pid,body='保留我的灵感'))
        self.amend()
        d=link.sync(state)
        self.assertEqual(d['projects'][0]['title'],'自定标题')
        self.assertEqual(d['sources'][0]['progress'],'已修改引言')
        notes=workspace.dispatch(state,dict(op='entries',project=pid))
        self.assertEqual([r['body'] for r in notes['entries']],['保留我的灵感'])
        key=d['candidates'][0]['key']
        d=link.sync(state,dict(op='vault-link',key=key,project=pid))
        self.assertEqual(len(d['projects']),1)
        self.assertEqual(len(d['sources']),2)
        d=link.sync(state,dict(op='vault-unlink',key=key,project=pid))
        d=link.sync(state,dict(op='vault-ignore',key=key))
        self.assertEqual((len(d['ignored']),len(d['candidates'])),(1,0))
        link.sync(state,dict(op='vault-restore',key=key))
        self.assertEqual(len(link.sync(state)['candidates']),1)

    def test_pause_archive_and_stop(self):
        d=link.sync(self.state,dict(op='vault-toggle',enabled=True))
        source=d['sources'][0]
        pid=source['project']
        self.amend()
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute('UPDATE auto_config SET value=?',(json.dumps({'enabled':False}),))
        self.assertTrue(link.sync(self.state)['problem'])
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute('DELETE FROM auto_config')
        workspace.dispatch(self.state,dict(op='archive',project=pid,archived=True))
        self.assertEqual(link.sync(self.state)['sources'][0]['version'],1)
        workspace.dispatch(self.state,dict(op='archive',project=pid,archived=False))
        self.assertEqual(link.sync(self.state)['sources'][0]['version'],2)
        link.sync(self.state,dict(op='vault-unlink',project=pid,key=source['key']))
        self.assertEqual(link.sync(self.state)['sources'],[])
        self.assertEqual(len(link.sync(self.state)['projects']),1)
        link.sync(self.state,dict(op='vault-toggle',enabled=False))
        with patch.object(link,'_read') as read:
            self.assertFalse(link.sync(self.state)['enabled'])
            read.assert_not_called()

    def test_duplicate_title_is_a_candidate(self):
        workspace.dispatch(self.state,dict(op='create',title='阅读体验论文'))
        d=link.sync(self.state,dict(op='vault-toggle',enabled=True))
        self.assertEqual(len(d['candidates']),2)
        self.assertEqual(len(d['projects']),1)
        self.assertEqual(d['sources'],[])
