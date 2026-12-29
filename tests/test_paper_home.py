"""Read a single synthetic paper without triggering indexing, translation or AI."""
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from archive import Archive
import auto_translate
from providers import Problem
import research
from test_review import seed
import workspace


class PaperHomeTest(unittest.TestCase):
    def test_paper_home(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root=Path(temp.name).resolve()
        seed(root)
        app=Archive(root)
        self.addCleanup(app.db.close)
        state=app.state
        with app.db as db:
            db.execute("UPDATE records SET info=json_set(info,'$.status','已归档','$.ended',1) WHERE id=1")
            db.execute('UPDATE paper_authors SET names=? WHERE rid=1',('["Test Author"]',))
            digest=db.execute('SELECT digest FROM records WHERE id=1').fetchone()[0]
        app.export()
        card=research.dispatch(dict(op='card',rid=1),state)

        def home(rid):
            with patch.object(research,'refresh',side_effect=AssertionError),patch.object(research,'invoke',side_effect=AssertionError):
                return research.dispatch(dict(op='paper-home',rid=rid),state)

        self.assertEqual(home(2)['status'],'待确认')
        self.assertFalse((state/workspace.DB_NAME).exists())
        self.assertFalse((state/auto_translate.DB).exists())
        for rid in (None,True,0,-1,1.1,'1',999):
            with self.assertRaises(Problem):home(rid)
        with workspace.database(state) as notes:
            notes.executemany("""INSERT INTO entries (rid,digest,deleted,updated,title,page,kind,body)
                VALUES (?,?,?,?,?,1,'笔记',?)""",[(rid,key,deleted,i,str(i),'文'*150) for i,(rid,key,deleted)
                in enumerate([(1,digest,0)]*4+[(1,digest,1),(1,'old',0),(2,digest,0)])])
        source=root/'论文库'/'example-1.pdf'
        draft=root/auto_translate.OUT/'example.pdf'
        draft.parent.mkdir(exist_ok=True)
        draft.write_bytes(source.read_bytes())
        with auto_translate.database(state) as jobs:
            jobs.execute("INSERT INTO jobs(rid,digest,phase,filename,checksum) VALUES(1,?,'done',?,?)",
                         (digest,draft.name,hashlib.sha256(draft.read_bytes()).hexdigest()))
        detail=home(1)
        self.assertEqual({k:detail[k] for k in card},card)
        self.assertEqual(detail['authors'],['Test Author'])
        self.assertEqual(detail['tags'],['阅读研究'])
        self.assertEqual((detail['status'],detail['date'],detail['page']),('已归档','2025-02-01',1))
        self.assertTrue(detail['ended'] and detail['abstract'] and detail['pdfReady'])
        self.assertEqual(detail['noteCount'],4)
        self.assertEqual([n['title'] for n in detail['notes']],['3','2','1'])
        self.assertEqual(detail['notes'][0]['body'],'文'*140)
        draft.write_bytes(b'changed')
        self.assertFalse(home(1)['pdfReady'])
        with app.db as db:
            db.execute("UPDATE records SET info=json_set(info,'$.status','重复下载') WHERE id=2")
            db.execute('UPDATE records SET pending=1 WHERE id=3')
        source.write_bytes(b'changed')
        for rid in (1,2,3):
            with self.assertRaises(Problem):home(rid)
