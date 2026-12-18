# -*- coding: utf-8 -*-
"""背景點擊模式（不移動系統游標）的單元測試。"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import mabinogi_helper as helper


class BackgroundInputTest(unittest.TestCase):
    def test_mouse_lparam_encodes_x_low_word_y_high_word(self):
        lp = helper._make_mouse_lparam(123, 456)
        self.assertEqual(lp & 0xFFFF, 123)
        self.assertEqual((lp >> 16) & 0xFFFF, 456)

    def test_mouse_lparam_masks_to_16_bits_each(self):
        lp = helper._make_mouse_lparam(70000, 40000)
        self.assertEqual(lp & 0xFFFF, 70000 & 0xFFFF)
        self.assertEqual((lp >> 16) & 0xFFFF, 40000)

    def test_click_at_uses_postmessage_in_background_mode(self):
        win = object()
        with mock.patch.object(helper, "BACKGROUND_INPUT", True), \
                mock.patch.object(helper, "background_click") as bg, \
                mock.patch.object(helper.pyautogui, "click") as fg:
            helper.click_at(win, 900, 500)
        bg.assert_called_once_with(win, 900, 500)
        fg.assert_not_called()

    def test_click_at_uses_pyautogui_in_foreground_mode(self):
        win = object()
        with mock.patch.object(helper, "BACKGROUND_INPUT", False), \
                mock.patch.object(helper, "background_click") as bg, \
                mock.patch.object(helper.pyautogui, "click") as fg:
            helper.click_at(win, 900, 500)
        fg.assert_called_once_with(900, 500)
        bg.assert_not_called()

    def test_background_click_requires_hwnd(self):
        with self.assertRaises(RuntimeError):
            helper.background_click(object(), 100, 100)


if __name__ == "__main__":
    unittest.main()
