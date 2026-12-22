"""Read-only integration against generated papers. No model requests or user configuration."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from archive import Archive
import paperdesk_mcp as mcp
from test_review import seed


class LibraryMCPTest(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name).resolve()
        seed(self.root)
        app=Archive(self.root)
        self.state=app.state
        with app.db as db:
            db.execute("""UPDATE records SET info=json_set(info, '$.status', '已归档') WHERE id=1""")
            db.execute("""UPDATE records SET info=json_set(info, '$.manuscript', 1) WHERE id=2""")
        app.export()
        app.db.close()

    def call(self,name,**args):
        return mcp.query(name,args,self.state)

    def test_retrieval_is_read_only_and_skips_drafts(self):
        files=list(self.state.glob('*.sqlite3'))+list((self.root/'论文库').glob('*.pdf'))
        def fingerprints():
            return [hashlib.sha256(p.read_bytes()).digest() for p in files]
        before=fingerprints()
        self.assertEqual(self.call('library_status')['papers'],2)
        self.assertEqual(self.call('search_papers',q='reading',archivedOnly=True)['total'],1)
        self.assertEqual(self.call('library_status')['pending'],1)
        self.assertEqual({p['id']:p['status'] for p in self.call('search_papers',q='reading')['papers']},
                         {1:'已归档',3:'待确认'})
        self.assertEqual(self.call('paper_card',rid=3)['paper']['status'],'待确认')
        self.assertEqual(self.call('read_page',rid=3,page=1)['paper']['status'],'待确认')
        with self.assertRaises(ValueError):
            self.call('read_page',rid=3,page=1,archivedOnly=True)
        hits=self.call('find_evidence',q='exercise',versions=True)['hits']
        self.assertEqual({1,3},{h['rid'] for h in hits})
        self.assertEqual({'待确认','已归档'},{h['paper']['status'] for h in hits})
        hits=self.call('find_evidence',q='exercise',versions=True,archivedOnly=True)['hits']
        self.assertEqual({1},{h['rid'] for h in hits})
        h=hits[0]
        page=self.call('read_page',rid=1,sid=h['sid'],page=h['page'])
        self.assertIn(h['quote'],page['text'])
        self.assertTrue(Path(page['paper']['path']).is_file())
        self.assertTrue(self.call('paper_card',rid=1)['excerpts'])
        values=self.call('find_parameters',q='delay',unit='ms',archivedOnly=True)['hits']
        self.assertTrue(values)
        self.assertTrue(all(v['rid']==1 and 'key' not in v['measures'][0] for v in values))
        self.assertEqual(before,fingerprints())

    def test_no_writes_or_arbitrary_paths(self):
        for name,args in [('analyze',{}),('trash',{}),('export',{}),('read_page',{'rid':2,'page':1}),
                          ('read_page',{'rid':1,'page':1,'path':'../secret'}),
                          ('find_evidence',{'q':'reading','limit':100}),('paper_card',{'rid':True})]:
            with self.subTest(name=name),self.assertRaises(ValueError):
                self.call(name,**args)
        (self.root/'论文库/example-1.pdf').write_bytes(b'changed fixture')
        with self.assertRaises(ValueError):
            self.call('read_page',rid=1,page=1)

    def test_stdio_contract(self):
        messages=[dict(id=1,method='initialize',params={'protocolVersion':'2025-06-18'}),
                  dict(method='notifications/initialized'),dict(id=2,method='tools/list'),
                  dict(id=3,method='tools/call',params={'name':'remove','arguments':{}})]
        stdin=''.join(json.dumps(dict(jsonrpc='2.0',**m))+'\n' for m in messages)
        p=subprocess.run([sys.executable,'-I','-S','-B',mcp.__file__],cwd=self.root,input=stdin.encode(),
                         capture_output=True,check=True,timeout=10)
        replies=[json.loads(line)['result'] for line in p.stdout.splitlines()]
        self.assertEqual(replies[0]['protocolVersion'],'2025-06-18')
        self.assertEqual(len(replies[1]['tools']),6)
        self.assertTrue(all(t['annotations']['readOnlyHint'] for t in replies[1]['tools']))
        self.assertTrue(replies[2]['isError'])
