"""Whole paragraph translation across a numbered display and normal-font expressions."""
import unittest
from unittest.mock import Mock

import fitz

from layout_pdf import prepare, render, translate_inline
from layout_flow import separate


def source():
    with fitz.open() as pdf:
        p=pdf.new_page()
        for x,y,text in [
            (42,95,'The total energy of the system is given by'),
            (112,123,'E = x + 2'), (242,123,'(12a)'),
            (42,150,'where x denotes the mean energy per sample.'),
            (42,210,'The model sets x = 4 and y = 5 in the same run.')]:
            p.insert_text((x,y),text)
        return pdf.tobytes()


class ParagraphFlowTests(unittest.TestCase):
    def test_short_last_word_before_the_equation(self):
        with fitz.open() as pdf:
            page=pdf.new_page()
            page.insert_text((55,100),'The cost of a single session can be calculated',fontsize=10)
            page.insert_text((43,112),'as',fontsize=10)
            page.insert_text((84,146),'T = 3x + 1',fontsize=10)
            plan=prepare(pdf.tobytes())
            self.assertTrue(plan['pages'][0]['blocks'][0]['text'].endswith('calculated as'))

    def test_one_request_for_both_sides_with_unchanged_display(self):
        raw=source()
        plan=prepare(raw)
        paragraph,plain=plan['pages'][0]['blocks']
        send=Mock(return_value='系统的总能量由下式给出 [M1]，其中 x 是每个样本的平均能量。')
        value=translate_inline(paragraph,send)
        send.assert_called_once()
        prompt=send.call_args.args[0]
        self.assertIn('given by [M1] where x',prompt)
        self.assertNotIn('E = x',prompt)
        self.assertTrue(separate(paragraph,value)[1].startswith('其中'))
        second=translate_inline(plain,lambda text:'在同一次运行中，模型设定 [M1] 和 [M2]。')
        translated=render(raw,plan,{0:value,1:second})
        self.assertEqual((plan['replaced'],plan['fallback_pages']),(2,[]))
        with fitz.open(stream=raw,filetype='pdf') as src, fitz.open(stream=translated,filetype='pdf') as out:
            area=fitz.Rect(38,105,310,134)
            self.assertEqual(src[0].get_pixmap(clip=area).samples,out[0].get_pixmap(clip=area).samples)
            text=out[0].get_text()
            for part in ['总能量','每个样本','x = 4','y = 5','(12a)']:
                self.assertIn(part,text)
            self.assertNotIn('[M',text)

    def test_refuse_partial_replacement_and_report_page(self):
        raw=source()
        plan=prepare(raw)
        paragraph=plan['pages'][0]['blocks'][0]
        answer=translate_inline(paragraph,Mock(side_effect=['译文漏掉了标记','系统能量如下','其中 x 为均值。']))
        self.assertEqual(separate(paragraph,answer),['系统能量如下','其中 x 为均值。'])
        second=translate_inline(plan['pages'][0]['blocks'][1],lambda s:'测试值 [M1] 和 [M2]。')
        result=render(raw,plan,{0:'丢失了公式位置',1:second})
        self.assertEqual((plan['replaced'],plan['fallback'],plan['fallback_pages']),(1,1,[1]))
        with fitz.open(stream=raw,filetype='pdf') as src, fitz.open(stream=result,filetype='pdf') as out:
            area=fitz.Rect(20,70,300,165)
            self.assertEqual(src[0].get_pixmap(clip=area).samples,out[0].get_pixmap(clip=area).samples)
