"""Disposable papers, synthetic identifiers and mocked network boundaries."""
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch,Mock

from archive import Archive
from providers import Problem
from test_review import seed
import snapshots
import workspace
import citations
from claim_review import assess,merge


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        seed(self.root)
        app=Archive(self.root)
        try:
            self.state=app.state
            with app.db as db:
                db.execute("UPDATE records SET info=json_set(info,'$.status','已归档') WHERE id IN (1,2)")
            app.export()
        finally:
            app.db.close()
        self.pid=self.op('create',title='稿件甲')['project']
        self.other=self.op('create',title='稿件乙')['project']

    def op(self,op,**data):
        return workspace.dispatch(self.state,dict(op=op,**data))

    def ref(self,op,**data):
        return self.op(op,project=self.pid,**data)

    def items(self):
        return self.ref('references')['items']

    def test_logic_warnings(self):
        q='The layout reduced reading time by 15 percent.'
        self.assertEqual(assess(q,dict(quote='In our simulation we assumed a reduction of 15 percent.'))['label'],'仿真设定')
        self.assertEqual(assess(q,dict(quote='The layout did not reduce reading time by 15 percent.'))['label'],'可能相反')
        self.assertEqual(assess(q,dict(quote='We measured a 15 percent increase.'))['label'],'可能相反')
        self.assertEqual(assess('阅读时间降低了。',dict(quote='未发现阅读时间降低。'))['label'],'可能相反')
        h=dict(quote='We measured 42 ms.',tag='原文摘录',units=['42 s'])
        h['assessment']=assess('The measured time was 42 s.',h)
        verdict=dict(label='直接支持',reason='The values match.',basis='42 ms')
        self.assertFalse(merge(h,dict(verdict,basis='42 seconds')))
        self.assertTrue(merge(h,verdict))
        self.assertEqual(h['assessment']['label'],'证据待核')

    @patch('claim_review.invoke')
    def test_ai_consent_ids_and_matching(self,invoke):
        text='学生进行新颖的短文练习。'
        local=self.op('match',text=text)
        self.assertFalse(local['claims'][0]['hits'])
        rev=self.op('review-model')['revision']
        with self.assertRaises(Problem):self.op('review-claims',text=text,revision=rev)
        with self.assertRaises(Problem):self.op('review-claims',text=text,revision=rev+1,confirm=True)
        invoke.assert_not_called()
        def fake(profile,key,prompt):
            payload=json.loads(prompt.rsplit('\n',1)[-1])
            if isinstance(payload,list):
                return {'reply':json.dumps(dict(queries=[dict(id=1,terms='new reading exercise')]))}
            source=payload['sources'][0]
            self.assertIn('reading exercise',source['quote'])
            result=dict(id=source['id'],label='部分支持',basis='reading exercise',reason='原文未交代对象是否为学生。')
            return {'reply':json.dumps(dict(checks=[dict(result,id=999),dict(result,basis='invented'),result]))}
        invoke.side_effect=fake
        got=self.op('review-claims',text=text,confirm=True,revision=rev)
        self.assertTrue(got['expanded'])
        self.assertEqual(got['checked'],1)
        hit=got['claims'][0]['hits'][0]
        self.assertEqual(hit['assessment']['label'],'部分支持')
        self.assertIn(hit['quote'],self.op('page',rid=hit['rid'],page=hit['page'])['text'])
        self.assertEqual(invoke.call_count,2)
        e=self.ref('save',body=text)['entry']
        claim=got['claims'][0]['claim']
        with self.assertRaises(Problem):
            self.ref('attach',id=e['id'],rev=1,source=dict(hit,claim='已过时的论述'))
        self.ref('attach',id=e['id'],rev=1,source=dict(hit,claim=claim))
        saved=self.ref('entries')['entries'][0]['refs'][0]
        self.assertEqual(saved['claim'],claim)
        self.assertIn(saved['assessment']['basis'],saved['quote'])
        self.assertEqual(saved['assessment']['reason'],hit['assessment']['reason'])
        with self.assertRaises(Problem):self.ref('attach',id=e['id'],rev=2,source=hit)

    def test_cited_and_pinned(self):
        self.ref('ref-add',rid=1)
        self.assertFalse(self.op('references',project=self.other)['items'])
        with self.assertRaises(Problem):self.ref('ref-add',rid=3)
        entry=self.ref('save',body='文献依据',kind='段落')['entry']
        self.ref('attach',id=entry['id'],rev=1,source=dict(rid=1,page=1,quote='42 ms'))
        row=self.items()[0]
        self.assertEqual(len(row['links']),1)
        self.assertIn('缺作者',row['warnings'])
        self.ref('ref-remove',rid=1,rev=row['rev'])
        self.assertEqual(len(self.items()),1)
        self.assertFalse(self.items()[0]['pinned'])
        self.ref('trash',id=entry['id'],rev=2)
        self.assertFalse(self.items())
        self.ref('restore',id=entry['id'],rev=3)
        self.assertEqual(self.items()[0]['links'][0]['quote'],'42 ms')

    def test_format_edit_conflict_and_restore(self):
        self.ref('ref-add',rid=1)
        f=dict(self.items()[0]['fields'],authors='Li, Min; Page, Alex',title='Study & 5%: {test}',doi='10.9999/fixture',
               year='2024',volume='3',issue='8',pages='9-12',venue='Example Journal')
        self.ref('ref-edit',rid=1,rev=1,fields=f)
        with self.assertRaises(Problem):self.ref('ref-edit',rid=1,rev=1,fields=f)
        with self.assertRaises(Problem):self.ref('ref-edit',rid=1,rev=2,fields=dict(f,doi='invented'))
        fmt=self.items()[0]['formats']
        self.assertIn(r'Study \& 5\%',fmt['bib'])
        self.assertIn('9--12',fmt['bib'])
        self.assertIn('Li, M.',fmt['apa'])
        self.assertIn('M. Li',fmt['ieee'])
        self.assertIn('[J]',fmt['gb'])
        self.ref('ref-add',rid=2)
        with self.assertRaises(Problem):self.ref('ref-edit',rid=2,rev=1,fields=f)
        self.ref('ref-edit',rid=2,rev=1,fields=dict(f,key='another'))
        self.assertIn('重复 DOI',self.items()[0]['warnings'])
        z=snapshots.create(self.state)
        dest=snapshots.restore(self.state,z)
        for path in ('citations.py','references.js','claim_review.py'):
            self.assertTrue((dest/path).is_file())
        self.state=dest/'运行数据'
        self.assertEqual(self.items()[0]['fields'],f)
        self.ref('archive',archived=True)
        with self.assertRaises(Problem):self.ref('ref-remove',rid=1,rev=2)
        self.assertEqual(len(self.items()),2)

    @patch('citations.requests.Session')
    def test_metadata_is_preview_only(self,session):
        self.ref('ref-add',rid=1)
        f=dict(self.items()[0]['fields'],doi='10.9999/fixture')
        request=dict(rid=1,rev=1,fields=f)
        with self.assertRaises(Problem):self.ref('ref-lookup',**request)
        session.assert_not_called()
        resp=Mock(status_code=200)
        get=session.return_value.__enter__.return_value.get
        get.return_value=resp
        details={'DOI':f['doi'],'title':['New title'],'author':[dict(family='Li',given='Min')],
                 'issued':{'date-parts':[[2024]]},'type':'journal-article'}
        resp.json.return_value={'message':details}
        preview=self.ref('ref-lookup',**request,confirm=True)['preview']
        self.assertEqual(preview['authors'],'Li, Min')
        self.assertEqual(get.call_args.kwargs['params'],{})
        self.assertNotEqual(self.items()[0]['fields']['title'],preview['title'])
        details['DOI']='10.9999/wrong'
        with self.assertRaises(Problem):self.ref('ref-lookup',**request,confirm=True)
