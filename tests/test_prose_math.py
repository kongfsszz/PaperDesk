"""Synthetic prose and equations sharing the same PDF font and text span."""
import re
import unittest

import fitz

import layout_pdf
from prose_math import plain_inline


def typeset(*rows):
    with fitz.open() as doc:
        page = doc.new_page()
        for i, row in enumerate(rows):
            page.insert_text((55, 90 + 14*i), row, fontsize=11, fontname='tiro')
        return doc.tobytes(), list(layout_pdf._lines(page))


class PlainMathTests(unittest.TestCase):
    def test_translate_paragraph_once_and_copy_original_math_only(self):
        src, lines = typeset(
            'For the first experiment we set x = 4 and y = 5 in the model.',
            'We use E = mc² when x_i <= 0.5 to compare the results.')
        block = plain_inline(lines)
        expected = ['x = 4', 'y = 5', 'E = mc²', 'x_i <= 0.5']
        self.assertEqual([item['text'] for item in block['inline']], expected)
        calls = []

        def translate(text):
            calls.append(text)
            return '实验采用[M1]和[M2]。满足[M4]时按[M3]计算。'

        result = layout_pdf.translate_inline(block, translate)
        self.assertEqual(calls, [block['template']])
        self.assertNotIn('=', calls[0])
        self.assertEqual(result, '实验采用⟦x = 4⟧和⟦y = 5⟧。满足⟦x_i <= 0.5⟧时按⟦E = mc²⟧计算。')
        with fitz.open(stream=src, filetype='pdf') as original, fitz.open() as output:
            target = output.new_page()
            for i, item in enumerate(block['inline']):
                clip = fitz.Rect(item['clip'])
                dest = fitz.Rect(60, 60+i*30, 60+clip.width, 60+i*30+clip.height)
                target.show_pdf_page(dest, original, 0, clip=clip)
            self.assertEqual(re.sub(r'\s+', '', target.get_text()), ''.join(expected).replace(' ', ''))

    def test_compact_equations_and_decimals(self):
        _, lines = typeset('For our experiment we use f(x)=2x + 5 and z >= -2.1e-5.')
        formulas = plain_inline(lines)['inline']
        self.assertEqual([item['text'] for item in formulas], ['f(x)=2x + 5', 'z >= -2.1e-5'])

    def test_detached_subscript_is_part_of_the_equation(self):
        with fitz.open() as doc:
            page = doc.new_page()
            x = 40
            for text, y, size in [('Use the parameter x', 90, 11), ('i', 92, 7),
                                  (' <= 0.5 for the current test case.', 90, 11)]:
                page.insert_text((x, y), text, fontname='tiro', fontsize=size)
                x += fitz.get_text_length(text, fontname='tiro', fontsize=size)
            item, = plain_inline(list(layout_pdf._lines(page)))['inline']
            self.assertEqual(item['text'], 'x_i <= 0.5')
            self.assertEqual(len(item['marks']), 1)
            self.assertTrue(fitz.Rect(item['clip']).contains(fitz.Rect(item['marks'][0])))

    def test_leave_unrelated_content_and_ambiguous_expressions_intact(self):
        for text in (
                'The first procedure finishes before the second one.',
                'P(t) = 2x + 5',
                'x = 4, y = 5',
                'Table 3. Results of the larger model for N = 4 elements',
                'Figure 4. A scatter plot of x = 1 for training data',
                'Department of Management, Institute of Statistics, Room x = 4',
                'Using x = 4 + unknown_function(t) yields the best final score.',
                'An existing [M1] placeholder and x = 4 cannot share an identifier.'):
            with self.subTest(text=text):
                _, lines = typeset(text)
                self.assertIsNone(plain_inline(lines))
        _, lines = typeset('The following equations define the entire estimator.', 'P(t) = 2x + 5')
        self.assertIsNone(plain_inline(lines))
