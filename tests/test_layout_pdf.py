"""Synthetic PDF test: two independent columns, a threshold, an equation and a table."""
import unittest
import fitz

from layout_pdf import prepare,render
from providers import Problem


class LayoutPDFTests(unittest.TestCase):
    def test_preserve_geometry_and_keep_unreliable_translations(self):
        with fitz.open() as doc:
            page=doc.new_page()
            for x,word in [(40,'first'),(315,'second')]:
                page.insert_textbox(fitz.Rect(x,90,x+230,200),
                                    f'The {word} column contains an independent passage on the network.',
                                    fontsize=11,fontname='tiro')
            page.insert_text((40,250),'The probability threshold is greater than 0.75.')
            page.insert_text((144,300),'P(t) = 2x + 5')
            page.draw_rect((50,370,545,480))
            page.draw_line((320,370),(320,480))
            page.draw_line((50,430),(545,430))
            page.insert_text((70,400),'Data values from the selected network')
            page.insert_text((400,400),'2.71828')
            doc.new_page()
            src=doc.tobytes()
        plan=prepare(src)
        parts=plan['pages'][0]['blocks']
        self.assertEqual(len(parts),3)
        results={0:'此为左栏。',1:'此为右栏。',2:'缺少数值的译文。'}
        with self.assertRaises(Problem):
            render(src,plan,{0:'不完整'})
        translated=render(src,plan,results)
        self.assertEqual((plan['replaced'],plan['fallback']),(2,1))
        with fitz.open(stream=src,filetype='pdf') as old,fitz.open(stream=translated,filetype='pdf') as new:
            self.assertEqual(len(new),len(old))
            self.assertEqual(old[0].rect,new[0].rect)
            self.assertIn('0.75',new[0].get_text())
            self.assertNotIn('column contains',new[0].get_text())
            self.assertLess(new[0].search_for('左栏')[0].x0,300)
            self.assertGreater(new[0].search_for('右栏')[0].x0,300)
            clip=fitz.Rect(0,220,590,510)
            self.assertEqual(old[0].get_pixmap(clip=clip).samples,new[0].get_pixmap(clip=clip).samples)
