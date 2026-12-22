"""Local-only fixtures for abstract boundaries and review previews."""
import hashlib
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import fitz

from abstracts import chinese, pdf_abstract
from bibliography import improve
from caj_reader import caj_info
from paper_review import handle
from source_probe import extract_abs, inspect
from test_review import seed


FIRST = '本研究比较两种阅读辅助方式对学生理解文章结构的影响。'
LAST = '结果显示分段提示有助于读者准确定位文章的主要观点。'


class AbstractTests(unittest.TestCase):
    def test_bilingual_and_boundaries(self):
        english = 'Abstract: This exercise helps readers find the topic of a story.\nKeywords: reading\n'
        for label in ('【摘  要】', '摘\n要：', '［中文摘要］', '内容提要　'):
            text = english + label + FIRST + LAST + '\n【关 键 词】阅读\n正文'
            self.assertEqual(extract_abs(text), (FIRST + LAST, True))
        self.assertTrue(extract_abs(english)[1])
        self.assertEqual(extract_abs('We have used an\nabstract concept to motivate further exploration of the story.\nKeywords'),('',False))
        self.assertIsNone(chinese(['目录\n摘要......1\n关键词......5']))
        self.assertIsNone(chinese(['摘要\n'+FIRST+LAST, '参考文献\n关键词：无']))
        self.assertIsNone(chinese(['研究摘要的写作形式\n'+FIRST+LAST+'\n关键词：阅读']))

    def test_continuation(self):
        pages = ['封面', '摘 要\nI\n阅读辅助方式分析\n中文摘要\n'+FIRST,
                 '示例大学硕士学位论文\n第 II 页\n'+LAST+'\nIII',
                 '阅读辅助方式分析\n- III -\n'+FIRST+'\n关键字：阅读']
        actual = chinese(pages, '阅读辅助方式分析')
        self.assertEqual(actual['abstract'], FIRST+LAST+FIRST)
        self.assertEqual((actual['page'], actual['pageEnd']), (2, 4))
        caj = caj_info({}, Path('阅读辅助方式分析_作者.caj'), pages)
        self.assertEqual((caj['abstract'],caj['page'],caj['pageEnd']), (FIRST+LAST+FIRST, 2, 4))

    def test_split_labels_and_read_only_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            seed(root)
            state = root/'运行数据'
            path = root/'论文库'/'example-1.pdf'
            with fitz.open() as d:
                page = d.new_page()
                # Body and margin labels are drawn in different text streams.
                for x,y,t in ((40,40,'阅读辅助方式分析'),(125,105,FIRST),(125,126,LAST),
                              (125,151,'阅读与理解'),(40,105,'【摘 要】'),(40,151,'【关键词】')):
                    page.insert_text((x,y), t, fontname='china-s', fontsize=10)
                page.insert_text((40,195),'Abstract: This is the English translation of the text on reading.')
                d.set_metadata({'title':'阅读辅助方式分析'})
                d.save(str(path))
            item = inspect(path)
            improve(item, path)
            self.assertEqual(item['abstract'], FIRST+LAST)
            self.assertEqual(item['page'], 1)
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            with closing(sqlite3.connect(state/'目录.sqlite3')) as db, db:
                db.execute('UPDATE records SET digest=? WHERE id=1', (digest,))
                old = db.execute('SELECT info FROM records WHERE id=1').fetchone()[0]
            from duplicate_review import identify
            doc = identify(1,old,'论文库/example-1.pdf',digest,0)
            with patch('review_assist.public_records') as network:
                res = handle(state,dict(op='extract-abstract',id=1,rev=doc['rev']))
                network.assert_not_called()
            self.assertEqual(res['abstract'], FIRST+LAST)
            with closing(sqlite3.connect(state/'目录.sqlite3')) as db, db:
                self.assertEqual(db.execute('SELECT info FROM records WHERE id=1').fetchone()[0], old)
                self.assertNotEqual(json.loads(old)['abstract'], res['abstract'])


    def test_columns_and_unlabelled(self):
        first = 'Students compared two ways of recording what they read and '
        last = 'found the reminders helped recall the main events in order.'
        with fitz.open() as d:
            p = d.new_page()
            p.insert_textbox((320,140,555,225),last,fontsize=10)
            p.insert_text((320,245),'Keywords: reading')
            p.insert_textbox((40,140,270,235),'Abstract: '+first,fontsize=10)
            p.insert_text((40,245),'Manuscript received in July.')
            self.assertEqual(pdf_abstract(d)['abstract'],first+last)
        with fitz.open() as d:
            p = d.new_page()
            p.insert_text((45,50),'Notes while reading')
            p.insert_text((45,79),'Example Author')
            p.insert_text((45,258),'1. Introduction')
            self.assertIsNone(pdf_abstract(d))
            p.insert_textbox((45,112,540,224), (first+last+' ')*2)
            result = pdf_abstract(d)
            self.assertIn('无标题',result['extraction'])
            self.assertEqual(result['abstract'],((first+last+' ')*2).strip())

    def test_cross_page_and_ocr(self):
        from abstract_layout import ocr_abstract
        opening = 'Reading notes improve the recall of children who used '
        closing = 'a guide to the story and a list of names in this exercise. '
        with fitz.open() as d:
            d.new_page().insert_textbox((315,540,540,650),'Abstract: '+opening)
            p = d.new_page()
            p.insert_text((45,34),'Example Author')
            p.insert_textbox((45,70,265,185),closing*2)
            p.insert_text((45,208),'CCS Concepts')
            result = pdf_abstract(d)
            self.assertEqual(result['pageEnd'],2)
            self.assertEqual(result['abstract'],(opening+closing*2).strip())
        self.assertIsNone(ocr_abstract('Abstract Corresponding author '+opening+closing+'Keywords',1))
        self.assertEqual(ocr_abstract('Abstract '+opening+closing+'Introduction',1)['abstract'],
                         (opening+closing).strip())
        self.assertEqual(chinese(['摘要\n'+FIRST+LAST+'\n一、引言\n正文'])['abstract'],FIRST+LAST)

    def test_model_only_locates_original_text(self):
        from review_assist import abstract_span, combine_abstract
        source = 'Children com-\npared two stories. They noted each character’s name.'
        point = dict(page=1,start='Children compared',end="each character's name.")
        self.assertEqual(abstract_span({1:source},point)['value'],source)
        self.assertIsNone(abstract_span({1:source+' '+source},point))
        self.assertIsNone(abstract_span({1:source.replace('two','[已隐藏]')},point))
        self.assertIsNone(abstract_span({1:source},dict(point,end='invented ending')))
        local = dict(page=3,pageEnd=4,abstract=FIRST+LAST,extraction='中文摘要至关键词')
        span = dict(page=3,pageEnd=4,start=FIRST[:15],end=LAST[-15:])
        self.assertIsNone(abstract_span({3:FIRST,4:LAST},span))
        self.assertEqual(abstract_span({},span,local)['value'],FIRST+LAST)
        result = dict(suggestions=[],warnings=[])
        combine_abstract(result,local)
        self.assertEqual(result['suggestions'][0]['pageEnd'],4)

    def test_without_heading(self):
        with fitz.open() as doc:
            p=doc.new_page()
            p.insert_text((50,45), 'A Study of Helpful Annotations')
            p.insert_text((50,80), 'Example Author')
            block='Students compared two methods of reading a short story. '*5
            p.insert_textbox(fitz.Rect(50,120,500,250),block)
            p.insert_text((50,280),'CCS Concepts: Human-centered computing')
            self.assertIsNone(pdf_abstract(doc))
            p.insert_text((50,320),'ACM Reference Format: Example Author.')
            self.assertEqual(pdf_abstract(doc)['abstract'], block.strip())
