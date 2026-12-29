"""Synthetic layout upgrades and protected inline translations, without a model."""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from bilingual import Reader
from providers import Problem


def layout(*pages):
    return {'pages': [{'blocks': [dict(text=text) for text in page]} for page in pages]}


class LayoutCacheTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = Path(folder.name).resolve()
        self.reader = Reader(self.state)
        mock = patch('local_translation.dispatch')
        self.send = mock.start()
        self.addCleanup(mock.stop)
        self.send.side_effect = lambda _, d: ({'models': {'a': 'A', 'b': 'B'}} if d.get('op') == 'models'
                                             else {'translation': d['model'] + ':' + d['text']})

    def cache(self, doc, model='a'):
        return self.reader.dispatch(dict(op='cache', doc=doc, model=model))['results']

    def test_only_unique_same_page_plain_text_is_copied_once_per_model(self):
        old = ['Model', 'Twice', 'Twice', 'Dup', 'Move', 'Formula', 'One', 'Same', 'Same']
        previous = dict(groups=[8, 0, 1], parts=old)
        legacy = sha256(json.dumps(['layout-v1', 'source', previous['groups'], old],
                                   ensure_ascii=False).encode()).hexdigest()
        doc = layout(['New', 'Model', 'Twice', 'Dup', 'Dup', 'Formula', 'one', 'Same'], [], ['Move', 'Same'])
        doc['pages'][0]['blocks'][5]['inline'] = ['symbol']
        doc['previous'] = previous
        handle = self.reader.register_layout('source', doc)
        self.assertFalse((self.state/'对照翻译.sqlite3').exists())
        with closing(self.reader.database()) as db, db:
            db.executemany('INSERT INTO results VALUES(?,?,?,?)',
                           [(legacy, model, i, model+str(i)) for model in 'ab' for i in range(len(old))])
            db.execute('INSERT INTO results VALUES(?,?,?,?)', (handle, 'b', 1, 'edited'))
        other = self.reader.register_layout('different', doc)
        self.assertEqual(self.cache(other), {})
        self.assertEqual(self.reader.register_layout('source', doc), handle)
        self.assertEqual(self.cache(handle), {1:'a0', 7:'a7', 9:'a8'})
        self.assertEqual(self.cache(handle, 'b'), {1:'edited', 7:'b7', 9:'b8'})
        self.reader.dispatch(dict(op='clear', doc=handle, model='a'))
        self.reader = Reader(self.state)
        self.assertEqual(self.reader.register_layout('source', doc), handle)
        self.assertEqual(self.cache(handle), {})
        self.assertEqual(self.cache(handle, 'b')[1], 'edited')
        unchanged = self.reader.register_layout('source', layout(old[:8], [], old[8:]))
        self.assertEqual(unchanged, legacy)
        self.assertEqual(len(self.cache(unchanged)), len(old))

    def test_inline_changes_identity_and_uses_callback_until_eviction(self):
        doc = layout(['Keep X', 'Plain'])
        legacy = self.reader.register_layout('source', doc)
        data = dict(op='part', doc=legacy, model='a', part=0)
        self.assertEqual(self.reader.dispatch(data)['translation'], 'a:Keep X')
        doc['previous'] = dict(groups=[2], parts=['Keep X', 'Plain'])
        doc['pages'][0]['blocks'][0]['inline'] = ['X']
        handle = self.reader.register_layout('source', doc)
        self.assertNotEqual(legacy, handle)
        self.assertEqual(self.cache(handle), {})
        data.update(doc=handle)
        with patch('layout_pdf.translate_inline', create=True,
                   side_effect=lambda block, send: send('Keep') + block['inline'][0]) as translate:
            for _ in range(2):
                self.assertEqual(self.reader.dispatch(data), {'translation': 'a:KeepX'})
            self.assertEqual(self.reader.dispatch(dict(data, part=1)), {'translation': 'a:Plain'})
            translate.assert_called_once()
        for i in range(8):
            self.reader.prepare(str(i), 'Sample', 1, {1:'Text'}, set())
        self.assertFalse(self.reader.inline)
        with self.assertRaises(Problem):
            self.reader.dispatch(data)
