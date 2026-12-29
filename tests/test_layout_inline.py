"""Mixed-font prose, a display equation and a bibliography that spans two pages."""
import re
import unittest
from unittest.mock import patch

import fitz

import layout_pdf


TITLE='II. NETWORK MODEL AND EDGE SELECTION'


def mixed_paper():
    with fitz.open() as doc:
        page=doc.new_page()
        page.insert_text((150,75),TITLE,fontname='tibo',fontsize=12)
        for y,runs in [
                (110,('We select a network of ', 'K = 4', ' servers to minimize the total delay for each task.')),
                (123,('The system assigns ', 'N = 8', ' mobile devices to the servers under the same policy.')),
                (136,('The experiment records the number of tasks that are completed before the deadline.',))]:
            x=55
            for i,text in enumerate(runs):
                font='tiit' if i==1 else 'tiro'
                page.insert_text((x,y),text,fontname=font,fontsize=10)
                x+=fitz.get_text_length(text,fontname=font,fontsize=10)
        page.insert_text((180,200),'P(t) = 2x + 5',fontname='tiit',fontsize=11)
        page.insert_text((210,270),'REFERENCES')
        page.insert_text((55,300),'[1] A. Sample. An example paper about network selection.')
        second=doc.new_page()
        second.insert_text((55,70),'A journal of research on the scheduling of tasks in networks.')
        second.insert_text((55,95),'[2] B. Sample. A second study on edge networks.')
        return doc.tobytes()


class InlineLayoutTests(unittest.TestCase):
    def test_translate_inline_prose_without_touching_equations_or_references(self):
        src=mixed_paper()
        # Stand in for a publisher's dedicated formula font using a built-in font.
        with patch.object(layout_pdf,'_MATH',re.compile(r'^Times-Italic$')):
            document=layout_pdf.prepare(src)
        first,second=document['pages']
        self.assertEqual(second['blocks'],[])
        self.assertEqual(len(first['blocks']),2)
        heading,body=first['blocks']
        self.assertEqual(heading['text'],TITLE)
        self.assertEqual(len(body['lines']),3)
        self.assertTrue(body['inline'])

        def translate(text):
            self.assertNotIn('K = 4',text)
            self.assertNotIn('N = 8',text)
            return '译文中的参数为'+'、'.join(re.findall(r'\[M\d+\]',text))+'。'

        translated=layout_pdf.translate_inline(body,translate)
        # A model that drops or duplicates anchors must not remove an equation.
        for reply in ('缺少参数','重复参数 [M1] [M1]'):
            recovered=layout_pdf.translate_inline(body,lambda text:reply if '[M' in text else '译文')
            self.assertNotIn('[M',recovered)
            for expression in ('K = 4','N = 8'):
                self.assertEqual(recovered.count(expression),1)
        results={heading['id']:'II. 网络模型与边缘选择',body['id']:translated}
        output=layout_pdf.render(src,document,results)
        self.assertEqual((document['replaced'],document['fallback']),(2,0))
        with fitz.open(stream=src,filetype='pdf') as old,fitz.open(stream=output,filetype='pdf') as new:
            self.assertEqual(len(new),len(old))
            text=re.sub(r'\s+','',new[0].get_text())
            for phrase in ('网络模型与边缘选择','译文'):
                self.assertIn(phrase,text)
            self.assertNotIn('Weselectanetwork',text)
            self.assertNotRegex(text,r'\[M\d+\]')
            for expression in ('K=4','N=8'):
                self.assertEqual(text.count(expression),1)
            # Check all pixels of the standalone equation and references.
            clip=fitz.Rect(0,165,550,350)
            self.assertEqual(old[0].get_pixmap(clip=clip).samples,new[0].get_pixmap(clip=clip).samples)
            self.assertEqual(old[1].get_pixmap().samples,new[1].get_pixmap().samples)
