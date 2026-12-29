"""Synthetic display equations and ambiguous gaps, with no model calls."""
import unittest
from unittest.mock import Mock

import fitz

from display_context import join_display
from layout_pdf import _lines


def display(tail='where x denotes the mean energy per sample.', shift=0, frame=False,
            equation='E = x + 2', label='(12a)', picture=False):
    with fitz.open() as doc:
        page = doc.new_page()
        blocks = []
        for x, y, text in [(42,95,'The total energy of the system is given by'),
                           (42+shift,150,tail)]:
            page.insert_text((x,y),text)
            blocks.append(dict(text=text,size=11,box=[x,y-11,x+224,y+2]))
        page.insert_text((112,123),equation)
        if label:
            page.insert_text((242,123),label)
        if frame:
            page.draw_rect((45,104,267,133))
        if picture:
            pix = fitz.Pixmap(fitz.csRGB, (0,0,3,3), False)
            pix.clear_with(128)
            page.insert_image((60,113,65,118),pixmap=pix)
        combine = Mock(return_value={'segments':blocks[:]})
        result = join_display(page,list(_lines(page)),blocks,combine)
        return result, blocks, combine


class DisplayContextTests(unittest.TestCase):
    def test_numbered_equation_links_prose(self):
        result, blocks, combine = display()
        combine.assert_called_once_with(blocks,['公式 (12a)'])
        self.assertEqual(result,[{'segments':blocks}])

    def test_ambiguous_or_unrelated_prose_is_not_joined(self):
        for args in ({'tail':'We ran another experiment to estimate the cost.'},
                     {'shift':270}, {'frame':True}, {'label':''}, {'picture':True},
                     {'equation':'E = x (3)'}, {'equation':'Sample categories'}):
            with self.subTest(args=args):
                result, blocks, combine = display(**args)
                combine.assert_not_called()
                self.assertEqual(result,blocks)
