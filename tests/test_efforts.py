"""Per-task model strength with mock requests only."""
import tempfile
import unittest
from unittest.mock import patch

from providers import Store, Problem, invoke
from paper_ai import cache_id, run_batch


class Efforts(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store=Store(folder.name)
        self.root=folder.name

    def test_pinned_codex_and_trial(self):
        self.store.dispatch('save',dict(id='codex',model='test-model',effort='medium',revision=0))
        state=self.store.dispatch('routes',dict(revision=1,routes={'ask':'codex::example'},
                                                routeEfforts={'ask':'high','read':'default'}))
        db=Store(self.root)
        self.assertEqual(db.view()['routeEfforts'],state['routeEfforts'])
        self.assertEqual(db.profile('classify')['effort'],'medium')
        self.assertEqual(db.profile('read')['effort'],'')
        self.assertEqual(db.profile('ask')['effort'],'high')
        self.assertIn('推理强度 high',db.model_label('ask'))
        query=dict(revision=2,task='ask',id='codex::example',text='example')
        with patch('providers.LocalCodex') as client:
            ask=client.return_value.__enter__.return_value.ask
            db.dispatch('ask',query)
            ask.assert_called_once_with('example','example','high')
            db.dispatch('ask',dict(query,effort='low'))
            ask.assert_called_with('example','example','low')
            self.assertEqual(db.profile('ask')['effort'],'high')
        db.dispatch('routes',dict(revision=2,routes={'ask':'codex::other'}))
        self.assertEqual(db.profile('ask')['effort'],'')

    def test_external_and_defaults(self):
        reply=dict(choices=[dict(message=dict(content='text'))],output_text='text',
                   content=[dict(type='text',text='text')])
        fields={'chat':('reasoning_effort','high'),'responses':('reasoning',{'effort':'high'}),
                'messages':('output_config',{'effort':'high'})}
        with patch('providers.request_json',return_value=reply) as send:
            for protocol,(field,payload) in fields.items():
                p=dict(id='new',name=protocol,model='sample',protocol=protocol,base='http://localhost/v1',
                       revision=self.store.rev,effort='high')
                pid=self.store.dispatch('save',p)['selected']
                profile,key=self.store.credentials(self.store.profile('ask',pid))
                invoke(profile,key,'sample')
                self.assertEqual(send.call_args.args[3][field],payload)
                invoke(dict(profile,effort=''),key,'sample')
                self.assertNotIn(field,send.call_args.args[3])
        self.store.dispatch('routes',dict(revision=self.store.rev,routes={'ask':pid},routeEfforts={'ask':'low'}))
        with self.assertRaises(Problem):
            self.store.dispatch('routes',dict(revision=self.store.rev,routeEfforts={'ask':'minimal'}))
        self.store.dispatch('save',dict(p,id=pid,revision=self.store.rev,model='other',effort=''))
        self.assertEqual(self.store.profile('ask')['effort'],'')

    def test_batch_and_cache(self):
        routes={'classify':'codex::test','read':'codex::test'}
        row={'title':'Sample','abstract':'Example text'}
        db=self.store
        db.dispatch('routes',dict(routes=routes,revision=0))
        prior=cache_id(row,routes,db)
        with patch('paper_ai.invoke',return_value={'reply':'[]','model':'test'}) as send:
            run_batch(db,routes,[row])
            self.assertEqual(send.call_count,1)
            send.reset_mock()
            db.dispatch('routes',dict(revision=1,routeEfforts={'classify':'low','read':'high'}))
            self.assertNotEqual(cache_id(row,routes,db),prior)
            run_batch(db,routes,[row])
            self.assertEqual([c.args[0]['effort'] for c in send.call_args_list],['low','high'])
