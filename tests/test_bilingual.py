"""A temporary born-digital PDF with an empty middle page, no external model."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import fitz

from bilingual import Reader
from providers import Problem


class BilingualTests(unittest.TestCase):
    def test_convert_before_translation_and_resume(self):
        with fitz.open() as pdf:
            pdf.new_page().insert_text((62, 60), "The delay is 5 ms.")
            pdf.new_page()
            pdf.new_page().insert_text((62, 60), "The rate is 100 Gbps.")
            raw = pdf.tobytes()
        with tempfile.TemporaryDirectory() as temp, patch('local_translation.dispatch') as send:
            reader = Reader(Path(temp).resolve())
            doc = reader.convert(raw)
            send.assert_not_called()
            self.assertEqual([p['page'] for p in doc['pages']], [1,2,3])
            self.assertFalse(doc['pages'][1]['blocks'])
            send.side_effect = lambda _, d: ({'models': {'a':'A','b':'B'}} if d.get('op') == 'models'
                                              else {'translation': d['text'] + ' · 测试'})
            data = dict(op='part', doc=doc['doc'], model='a', part=1)
            self.assertIn('100 Gbps', reader.dispatch(data)['translation'])
            other = Reader(reader.state)
            self.assertEqual(other.convert(raw)['doc'], doc['doc'])
            other.dispatch(data)
            self.assertEqual(sum('text' in c.args[1] for c in send.call_args_list), 1)
            self.assertFalse(other.dispatch(dict(data,op='cache',model='b'))['results'])
            with self.assertRaises(Problem):
                other.dispatch(dict(data,part=2))
            other.dispatch(dict(data,op='clear'))
            self.assertFalse(other.dispatch(dict(data,op='cache'))['results'])
