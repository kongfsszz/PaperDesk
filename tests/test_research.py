"""Local-only integration checks on synthetic evidence. No credentials or real papers."""
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import requests
import threading
import hashlib
import time
import research as api
import retrieval as kb
from archive import Archive
from providers import Problem
from model_center import Service
from reading_extract import quantities
from research_index import build, connect

class ResearchTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        self.state=self.home/'运行数据'
        self.a=Archive(self.home)
        self.addCleanup(self.a.db.close)
        self.add(1,'Distributed training with optical switching')
        self.add(2,'Distributed training with optical switching')
        self.add(3,'PON optical switch study')
        self.a.export()

    def add(self,rid,title):
        path=f'论文库/test{rid}.pdf'
        content=b'%PDF-fixture'+bytes([rid])
        (self.home/path).write_bytes(content)
        meta=json.dumps(dict(title=title,zh='分布式训练中的光交换',topic='光网络',kind='PDF',
                 status='已归档',keywords=['光开关'],pages=2))
        pages=['We address the problem of slow optical switches in modern data centers. We propose a new optical switch with a flexible design.',
               'We evaluate the design in an experimental testbed. The results show a reconfiguration time of 20 μs for the optical switch. We do not simulate link faults under high network loads.']
        with self.a.db as db:
            db.execute('insert into records values(?,?,?,?,0)',(rid,hashlib.sha256(content).hexdigest(),path,meta))
            for n,text in enumerate(pages,1):db.execute('insert into pages values(?,?,?)',(rid,n,text))
            db.execute('insert into indexed values(?,?)',(rid,2))

    def runop(self,op,**kwargs):
        return api.dispatch(dict(op=op,**kwargs),self.state)

    def test_search_and_read(self):
        s=self.runop('find',q='光开关的重构时间是多少？')
        self.assertEqual(len(s['hits']),2)
        self.assertEqual(len(self.runop('find',q='光开关重构时间',versions=True)['hits']),3)
        p=self.runop('card',rid=1)
        self.assertTrue(all(p['fields'].values()),p['fields'])
        h=s['hits'][0]
        self.assertEqual(h['page'],2)
        self.assertIn('20 μs',h['quote'])
        loc=self.runop('page',rid=h['rid'],sid=h['sid'],page=2)
        self.assertIn(loc['quote'],loc['text'])
        with self.assertRaises(ValueError):self.runop('page',rid=h['rid'],sid=h['sid'],page=1)
        self.assertEqual(self.runop('audit')['missing'],0)
        self.add(4,'Unseen experiment')
        self.assertEqual(self.runop('overview')['papers'],4)
        self.assertEqual(build(self.state)['updated'],0)

    def test_params_and_review(self):
        h=self.runop('values',kind='时间',unit='μs',rid=1)['hits'][0]
        m=h['measures'][0]
        self.assertEqual((m['value'],m['unit']),('20','μs'))
        with self.assertRaises(ValueError):self.runop('review',mid=m['mid'],key='invalid',verdict='已核')
        self.runop('review',mid=m['mid'],key=m['key'],verdict='已核',note='test')
        self.assertEqual(len(self.runop('values',verdict='已核')['hits']),1)
        self.runop('review',mid=m['mid'],key=m['key'],verdict='排除')
        self.assertEqual(self.runop('find',q='重构时间',rid=1)['hits'],[])
        self.assertEqual(self.runop('export')['records'],3)
        self.assertFalse(list(quantities('The commercial switching time is on the order of 10s of milliseconds.')))
        self.assertFalse(list(quantities('The loss is 0. 155 dB/km at this wavelength.')))
        self.assertEqual(next(quantities('The threshold is set to 0.2 dB/km.'))['value'],'0.2')
        self.assertEqual(next(quantities('The demand is between 4 and 16 Gbps.'))['value'],'4 and 16')

    def test_empty_unsupported_and_invalid_ai(self):
        with patch('research.invoke') as ask:
            self.assertEqual(self.runop('answer',q='nullzzmatter523')['hits'],[])
            ask.assert_not_called()
        sources=[dict(ref='E1',quote='The optical switch operates at 20 μs.')]
        for item in ['{"text":"测试","refs":["E3"]}', '{"text":"间隔为 99 μs","refs":["E1"]}',
                     '{"text":"时间为 20 ms","refs":["E1"]}']:
            with self.assertRaises(Problem):api.checked_claims('{"claims":['+item+']}',sources,False)
        reply=api.checked_claims('{"claims":[{"text":"时间为 20 μs","refs":["E1"]}]}',sources,False)
        self.assertEqual(reply[0]['refs'],['E1'])

    def test_opt_in_only(self):
        # An existing installation which chose a model may opt in separately to full-text excerpts.
        (self.state/'模型配置.json').write_text(json.dumps(dict(version=1,archive=dict(mode='model',rules='',notify=True))),encoding='utf8')
        self.assertFalse(api.preference(self.state))
        with patch('research.analyze') as ask:
            api.enqueue(self.state,1)
            ask.assert_not_called()
        with self.assertRaises(Problem):self.runop('auto',enabled=True,revision=999)
        self.runop('auto',enabled=True,revision=0)
        self.assertTrue(api.preference(self.state))
        reply={'model':'simulation','reply':'{"claims":[{"field":"question","text":"测试光交换。","refs":["E1"]}]}'}
        with patch('research.invoke',return_value=reply) as ask:
            api.enqueue(self.state,1)
            for _ in range(120):
                if not api._active:break
                time.sleep(.025)
            self.assertEqual(ask.call_count,1)
            self.assertTrue(self.runop('card',rid=1)['analysis'])
            self.assertIsNone(self.runop('card',rid=2)['analysis'])
        self.runop('auto',enabled=False,revision=0)
        self.assertFalse(api.preference(self.state))

    def test_ocr_is_an_overlay(self):
        db=self.a.db
        digest,meta=db.execute('select digest,info from records where id=1').fetchone()
        m=json.loads(meta)
        m.update(pages=3,extraction='Windows OCR')
        with db:db.execute('update records set info=? where id=1',(json.dumps(m),))
        folder=self.state/'逐页识别'
        folder.mkdir()
        text='We evaluate the prototype switch at an optical switching time of 13 ms.'
        (folder/(digest+'.json')).write_text(json.dumps(dict(digest=digest,pages={'3':text})),encoding='utf8')
        self.a.export()
        self.assertEqual(self.runop('page',rid=1,page=3)['text'],text)
        self.assertEqual(self.runop('card',rid=1)['paper']['indexed'],3)
        self.assertEqual(build(self.state)['updated'],0)
        self.assertEqual(db.execute('select count(*) from pages where record=1').fetchone()[0],2)
        self.assertEqual(self.runop('audit')['missing'],0)
        hit=self.runop('values',rid=1,unit='ms')['hits'][0]
        self.assertIn('核对',hit['tag'])
        self.assertEqual(hit['page'],3)

    def test_no_direct_document_access(self):
        srv=Service(self.state,port=0)
        self.addCleanup(srv.server_close);self.addCleanup(srv.shutdown)
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        url='http://'+srv.host
        with requests.Session() as client:
            client.trust_env=False
            h={'Origin':url,'X-Paperdesk':srv.nonce}
            self.assertEqual(client.get(url+'/api/paper').status_code,404)
            self.assertEqual(client.post(url+'/api/research',json=dict(op='overview')).status_code,403)
            self.assertEqual(client.post(url+'/api/paper',headers=h,json={'rid':99}).status_code,400)
            self.assertEqual(client.post(url+'/api/paper',headers=h,json={'rid':1}).content,(self.home/'论文库/test1.pdf').read_bytes())
            (self.home/'论文库/test1.pdf').write_bytes(b'different')
            self.assertEqual(client.post(url+'/api/paper',headers=h,json={'rid':1}).status_code,400)
            self.assertEqual(client.post(url+'/api/research',headers=h,json=dict(op='card',rid=2)).json()['paper']['id'],2)

if __name__=='__main__':unittest.main()
