"""Logical labels and the actual presentation forms handed to a FONT curve."""
import unittest

from sand3d._arabic import visual_text


class ArabicLabels(unittest.TestCase):
    def test_contextual_forms(self):
        self.assertEqual(visual_text('ببت'), '\ufe96\ufe92\ufe91')  # final, medial, initial
        self.assertEqual(visual_text('باب'), '\ufe8f\ufe8e\ufe91')  # alef cannot join forward
        self.assertEqual(visual_text('پپ'), '\ufb57\ufb58')

    def test_lam_alef(self):
        self.assertEqual(visual_text('لا'), '\ufefb')
        self.assertEqual(visual_text('بلا'), '\ufefc\ufe91')

    def test_transparent_mark(self):
        self.assertEqual(visual_text('بَت'), '\ufe96\ufe91\u064e')

    def test_numbers(self):
        for number in ('123', '12.50', '١٢٫٥٠'):
            with self.subTest(number=number):
                self.assertEqual(visual_text('باب ' + number), number + ' \ufe8f\ufe8e\ufe91')

    def test_mixed_labels(self):
        self.assertEqual(visual_text('A12 باب B3'), 'A12 \ufe8f\ufe8e\ufe91 B3')
        self.assertEqual(visual_text('باب (A12)'), '(A12) \ufe8f\ufe8e\ufe91')

    def test_line_boundaries(self):
        self.assertEqual(visual_text('لا\r\nA8\nبلا\n'), '\ufefb\r\nA8\n\ufefc\ufe91\n')

    def test_passthrough(self):
        for label in ('', 'A8', 'café', 'שלום', '\ufe8f\ufe8e\ufe91', '\u2067باب\u2069'):
            self.assertEqual(visual_text(label), label)
