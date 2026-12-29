"""Synthetic inbox with a stub translator. No downloads, credentials or live model."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import fitz
from archive import Archive
from auto_translate import Worker, options, pdf_file, ready_ids, english, store_pdf
from bilingual import Reader
from providers import Problem
from test_modes import SPACE, BIO, document


class AutomaticTests(unittest.TestCase):
    def test_opt_in_retry_cache_and_no_overwrite(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        a = Archive(Path(tmp.name))
        self.addCleanup(a.db.close)
        reader = Reader(a.state)
        worker = Worker(a.state, reader)
        calls = []

        def stub(folder, data):
            if data.get('op') == 'models':
                return {'models': {'large':'Manual', 'vox':'VoxNexus'}}
            calls.append(data['model'])
            if len(calls) == 1:
                raise Problem('模拟模型中断')
            return {'translation':'中文测试译文'}

        def ingest():
            a.scan(0)
            a.scan(0)
            self.assertFalse(a.errors)

        def action(op, **data):
            return options(a.state, dict(data,op=op))

        with patch('local_translation.dispatch', side_effect=stub):
            self.assertFalse(action('status')['enabled'])
            self.assertEqual(action('status')['model'], 'vox')
            document(a.inbox, *SPACE)
            ingest()
            action('save',enabled=True,pdf=True,model='vox')
            src = document(a.inbox, *BIO)
            raw = src.read_bytes()
            ingest()
            src.write_bytes(raw)
            ingest()
            self.assertEqual(action('status')['pending'], 1)
            self.assertFalse(english('研究论文', '本文讨论光通信中的传输时延和网络能耗。'*25))
            action('save',enabled=False,pdf=True,model='vox')
            self.assertFalse(worker.run_one())
            self.assertFalse(calls)
            action('save',enabled=True,pdf=True,model='vox')
            worker.run_one()
            self.assertEqual(action('status')['failed'], 1)
            self.assertFalse(ready_ids(a.state))
            action('retry')
            worker.run_one()
            self.assertEqual(ready_ids(a.state), [2])
            self.assertEqual(set(calls), {'vox'})
            out = pdf_file(a.state,2)
            with fitz.open(out) as pdf:
                self.assertIn('中文测试译文',pdf[0].get_text())
            name, _ = store_pdf(a.state,2,BIO[0],b'different')
            self.assertNotEqual(name,out.name)
            self.assertEqual(pdf_file(a.state,2),out)
            self.assertEqual((a.root/a.db.execute('SELECT path FROM records WHERE id=2').fetchone()[0]).read_bytes(),raw)
            handle = reader.dispatch(dict(op='prepare',rid=2))['doc']
            self.assertIn(0,reader.dispatch(dict(op='cache',doc=handle,model='vox'))['results'])
