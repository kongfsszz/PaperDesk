"""Local author search across the exported catalog and read-only MCP. Fictional fixtures only."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import fitz

from archive import Archive
import author_index
import knowledge
import library_view
import paperdesk_mcp
import paper_review
import workspace


class AuthorSearchTest(unittest.TestCase):
    def test_local_byline_search(self):
        with tempfile.TemporaryDirectory() as folder:
            app=Archive(Path(folder))
            try:
                for rid,byline in enumerate(('Mei Lin, Alice Lane, and Jo Li','林晓，李明','Alice Liu'),1):
                    path=app.root/'论文库'/f'study-{rid}.pdf'
                    title=f'Reading Exercise {rid}'
                    with fitz.open() as pdf:
                        page=pdf.new_page()
                        page.insert_text((60,60),title)
                        page.insert_text((60,88),byline,fontname='china-s' if rid==2 else 'helv')
                        page.insert_text((60,107),'Example University, Example City')
                        page.insert_text((60,135),'Abstract: A reading exercise citing Sam Brook.')
                        page.insert_text((60,156),'References')
                        page.insert_text((60,177),'Mei Lin')
                        pdf.set_metadata({'author':'Administrator'})
                        pdf.save(str(path))
                    meta=dict(title=title,zh='阅读练习',topic='阅读',venue='示例期刊',year='2026',
                              source='本地',original=path.name,kind='PDF',pages=1,date='2026-01-01',
                              abstract='A reading exercise citing Sam Brook.',page=1,
                              status='待确认' if rid==2 else '已归档',reason='',basis='示例',keywords=[],tags=[])
                    digest=hashlib.sha256(path.read_bytes()).hexdigest()
                    with app.db:
                        app.db.execute('INSERT INTO records VALUES(?,?,?,?,0)',
                                       (rid,digest,path.relative_to(app.root).as_posix(),json.dumps(meta)))
                    knowledge.link_pages(app,rid,path,meta)
                before=app.db.execute('SELECT info FROM records ORDER BY id').fetchall()
                app.export()
                self.assertEqual(before,app.db.execute('SELECT info FROM records ORDER BY id').fetchall())
                with patch.object(author_index,'extract',side_effect=AssertionError('already indexed')):
                    author_index.refresh(app.root,app.db)
                rows=library_view.dispatch(app.state,dict(op='catalog'))[0]['rows']
                by_id={r['id']:r['authors'] for r in rows}
                self.assertEqual(by_id,{1:['Mei Lin','Alice Lane','Jo Li'],2:['林晓','李明'],3:['Alice Liu']})
                self.assertEqual(paper_review.queue(app.state)['rows'][0]['authors'],by_id[2])
                self.assertTrue(all(p['authors']==by_id[p['id']] for p in workspace.catalog(app.state)['papers']))
                def search(**args):
                    return [r['id'] for r in paperdesk_mcp.query('search_papers',args,app.state)['papers']]
                self.assertEqual(search(author='LIN, mei'),[1])
                self.assertEqual(search(q='LI'),[1])
                self.assertEqual(search(author='李 明'),[2])
                self.assertEqual(search(author='林晓',archivedOnly=True),[])
                self.assertEqual(search(author='Mei Lane'),[])
                self.assertEqual(search(author='Sam Brook'),[])
                self.assertEqual(search(author='Lin',q='Exercise 2'),[])
                self.assertEqual(search(q='exercise',author='Alice'),[3,1])
            finally:
                app.db.close()
