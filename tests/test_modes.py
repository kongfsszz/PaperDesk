"""Temporary-library tests with no external API calls."""
import json,unittest,tempfile
from pathlib import Path
from unittest.mock import patch
import fitz
from providers import Store,Problem
from archive import Archive
from paper_ai import obtain
from research import preference
from topic_rules import local,topic_name,custom_rules

BIO=('Biodiversity and Flowering Times of Alpine Plants',
     'This illustrative ecology review compares seasonal flowering times, plant diversity, and habitat descriptions for alpine meadows. It summarizes earlier observations without reporting any new measurements.')
SPACE=('A Review of Spiral Galaxies and Stellar Populations',
       'This illustrative review discusses astronomical observations of spiral galaxies. It compares descriptions of stellar populations, galaxy morphology and the history of astronomical surveys.')

def document(folder,title,abstract,venue='Journal of Sample Studies'):
    with fitz.open() as doc:
        page=doc.new_page()
        page.insert_text((32,39),venue.upper()+', VOL. 7, NO. 1, 2025',fontsize=9)
        page.insert_textbox(fitz.Rect(28,55,566,134),title,fontsize=18)
        page.insert_textbox(fitz.Rect(32,155,564,480),'Abstract: '+abstract+'\nIndex Terms: survey, observations.\nI. INTRODUCTION\nThis is a synthetic document used to test a literature library.',fontsize=12)
        doc.set_metadata(dict(title=title,subject=venue+';2025;7;1'))
        dst=folder/'example.pdf'
        doc.save(str(dst))
    return dst

class ModeTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.a=Archive(Path(tmp.name))
        self.addCleanup(self.a.db.close)
        self.store=Store(self.a.state)
    def set_mode(self,mode,rule=''):
        p=dict(mode=mode,rules=rule,notify=True)
        return self.store.dispatch('routes',dict(archive=p,routes=self.store.routes,revision=self.store.rev))
    def ingest(self,sample):
        path=document(self.a.inbox,*sample)
        self.a.scan(0);self.a.scan(0)
        self.assertFalse(self.a.errors,self.a.errors)
        self.assertFalse(path.exists())
        rel,meta=self.a.db.execute('select path,info from records where pending=0 order by id desc limit 1').fetchone()
        self.assertTrue((self.a.root/rel).is_file())
        return rel,json.loads(meta)
    def test_offline_default(self):
        self.assertEqual(self.store.archive['mode'],'rules')
        with patch('paper_ai.invoke',side_effect=AssertionError('unexpected model call')) as spy:
            rel,meta=self.ingest(BIO)
            self.assertEqual(meta['topic'],'生物学')
            self.assertIn('论文库/生物学/Journal of Sample Studies/2025/',rel)
            self.assertEqual(meta['zh'],BIO[0])
            self.assertFalse(meta['models'])
            self.assertFalse(meta['summary'])
            self.assertTrue(meta['abstract'])
            spy.assert_not_called()
            print('local',rel)
    def test_other_topics(self):
        self.set_mode('rules','天文学 = galaxy, galaxies, 恒星, 星系')
        self.assertFalse(preference(self.a.state))
        rel,meta=self.ingest(SPACE)
        self.assertIn('论文库/天文学/',rel)
        self.assertEqual(meta['archiveMode'],'rules')
        self.assertEqual(local(dict(title='Ecology and biodiversity'))['topic'],'生物学')
        self.assertEqual(local(dict(title='生态学与生物多样性'))['topic'],'生物学')
        rel,unknown=self.ingest(('An Unmapped Example Survey','This is an illustrative academic abstract with no clear subjects for matching the default vocabulary. All statements are illustrative examples.'))
        self.assertIn('方向待核',rel)
        self.assertEqual(unknown['status'],'待确认')
    def test_archive_notices(self):
        from unittest.mock import Mock
        self.a.tray=Mock()
        self.ingest(BIO)
        self.assertEqual([c.args[0] for c in self.a.tray.popup.call_args_list],['论文已存入收件箱','分类完成 · 已归档'])
        self.assertIn('生物学',self.a.latest['text'])
        self.a.tray.popup.reset_mock()
        self.store.dispatch('routes',dict(archive=dict(mode='rules',rules='',notify=False),routes=self.store.routes,revision=self.store.rev))
        self.ingest(SPACE)
        self.a.tray.popup.assert_not_called()

    def test_existing_config_keeps_user_choice(self):
        self.store.path.write_text(json.dumps(dict(version=1,routes={'read':'codex'})),encoding='utf8')
        self.assertEqual(Store(self.a.state).archive['mode'],'model')

    def test_dynamic_model_topic(self):
        self.set_mode('model')
        def answer(*args):
            return dict(model='fixture',reply=json.dumps([dict(i=0,zh='星系形态学文献综述',topic='星系天文学',kw=['星系'],summary='比较了星系形态研究。')]))
        with patch('paper_ai.invoke',side_effect=answer):
            rel,meta=self.ingest(SPACE)
        self.assertIn('论文库/星系天文学/',rel)
        self.set_mode('rules')
        with patch('paper_ai.invoke') as model:
            self.assertEqual(obtain([dict(title=SPACE[0],abstract=SPACE[1])],self.a.state)[0][0]['archiveMode'],'rules')
            model.assert_not_called()
    def test_pending_folder(self):
        self.set_mode('model','天文学 = galaxies, galaxy')
        uncertain=dict(i=0,zh='星系研究',topic='方向待核',kw=[],summary='比较天文观测。')
        with patch('paper_ai.invoke',return_value=dict(model='fixture',reply=json.dumps([uncertain]))):
            rel,meta=self.ingest(SPACE)
        self.assertIn('论文库/天文学/Journal of Sample Studies/2025/',rel)
        self.assertTrue(meta['provisionalTopic'])
        self.assertEqual(meta['status'],'待确认')
        self.assertIn('方向待核',meta['reason'])
        self.assertFalse((self.a.root/'待确认').exists())
    def test_reject_paths(self):
        for x in (r'..\other','D:新方向','../生物学','论文库','运行数据','其他','a','COM1'):
            self.assertFalse(topic_name(x))
        with self.assertRaises(Problem):self.set_mode('rules','../目录 = hi')
        self.assertEqual(self.store.rev,0)
    def test_model_off_when_requested(self):
        self.set_mode('model')
        self.assertTrue(preference(self.a.state,dict(enabled=True,revision=self.store.rev)))
        self.set_mode('rules')
        self.assertFalse(preference(self.a.state))
        with self.assertRaises(Problem):preference(self.a.state,dict(enabled=True,revision=self.store.rev))
if __name__=='__main__':unittest.main()
