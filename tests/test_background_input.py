# -*- coding: utf-8 -*-
"""不搶前景的游標借用點擊模式單元測試（v27）。"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import mabinogi_helper as helper


class BackgroundInputTest(unittest.TestCase):
    def setUp(self):
        helper._click_streak.update(x=0, y=0, count=0, time=0.0, last_foreground_try=0.0)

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
                mock.patch.object(helper, "cursor_borrow_click") as bg, \
                mock.patch.object(helper.pyautogui, "click") as fg:
            helper.click_at(win, 900, 500)
        bg.assert_called_once_with(win, 900, 500)
        fg.assert_not_called()

    def test_click_at_uses_pyautogui_in_foreground_mode(self):
        win = object()
        with mock.patch.object(helper, "BACKGROUND_INPUT", False), \
                mock.patch.object(helper, "cursor_borrow_click") as bg, \
                mock.patch.object(helper.pyautogui, "click") as fg:
            helper.click_at(win, 900, 500)
        fg.assert_called_once_with(900, 500)
        bg.assert_not_called()

    def test_cursor_borrow_click_requires_hwnd(self):
        with self.assertRaises(RuntimeError):
            helper.cursor_borrow_click(object(), 100, 100)


class StuckForegroundGuardTest(unittest.TestCase):
    def setUp(self):
        helper._click_streak.update(x=0, y=0, count=0, time=0.0, last_foreground_try=0.0)

    def test_third_covered_repeat_forces_foreground_and_skips_click(self):
        win = object()
        with mock.patch.object(helper, "_is_click_point_covered", return_value=True) as covered, \
                mock.patch.object(helper, "_force_game_foreground", return_value=True) as force, \
                mock.patch.object(helper, "cursor_borrow_click") as click, \
                mock.patch("builtins.print"):
            r1 = helper.click_at(win, 1000, 500)
            r2 = helper.click_at(win, 1001, 501)
            r3 = helper.click_at(win, 1002, 499)
        self.assertTrue(r1)
        self.assertTrue(r2)
        self.assertFalse(r3)              # 被遮住 → 這一輪不點舊座標
        self.assertEqual(click.call_count, 2)
        force.assert_called_once_with(win)
        covered.assert_called_once()

    def test_repeat_on_visible_game_does_not_force_foreground(self):
        win = object()
        with mock.patch.object(helper, "_is_click_point_covered", return_value=False) as covered, \
                mock.patch.object(helper, "_force_game_foreground") as force, \
                mock.patch.object(helper, "cursor_borrow_click") as click, \
                mock.patch("builtins.print"):
            results = [helper.click_at(win, 1000, 500) for _ in range(3)]
        self.assertEqual(results, [True, True, True])
        self.assertEqual(click.call_count, 3)
        force.assert_not_called()
        covered.assert_called_once()

    def test_different_click_locations_reset_repeat_count(self):
        win = object()
        with mock.patch.object(helper, "_is_click_point_covered") as covered, \
                mock.patch.object(helper, "cursor_borrow_click"), \
                mock.patch("builtins.print"):
            helper.click_at(win, 1000, 500)
            helper.click_at(win, 1000, 500)
            helper.click_at(win, 300, 300)
            helper.click_at(win, 1000, 500)
        covered.assert_not_called()  # 第三次換位置，計數已重置

if __name__ == "__main__":
    unittest.main()
