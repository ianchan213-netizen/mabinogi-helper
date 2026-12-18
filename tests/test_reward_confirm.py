# -*- coding: utf-8 -*-
"""畫面辨識回歸測試（升級獎勵按鈕、跳過動畫文字；不需要遊戲或螢幕）。"""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import mabinogi_helper as helper


WIDTH, HEIGHT = 1250, 1000


def blank_screen():
    return np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)


def reward_zone():
    x1, x2 = int(WIDTH * helper.REWARD_CONFIRM_ZONE[0]), int(WIDTH * helper.REWARD_CONFIRM_ZONE[1])
    y1, y2 = int(HEIGHT * helper.REWARD_CONFIRM_ZONE[2]), int(HEIGHT * helper.REWARD_CONFIRM_ZONE[3])
    return x1, x2, y1, y2


class RewardConfirmTest(unittest.TestCase):
    def test_bright_blue_fog_is_not_a_confirm_button(self):
        """舊版 bug：卡片選擇畫面底部的藍色亮霧被 find_bright 當成「確定」。"""
        img = blank_screen()
        x1, x2, y1, y2 = reward_zone()
        img[y1:y2, x1:x2] = (62, 71, 116)

        self.assertIsNotNone(
            helper.find_bright(img, WIDTH, HEIGHT, helper.REWARD_CONFIRM_ZONE, helper.REWARD_CONFIRM_MIN)
        )
        self.assertIsNone(helper.find_reward_confirm(img, WIDTH, HEIGHT))

    def test_green_confirm_button_is_detected(self):
        img = blank_screen()
        img[940:990, 420:780] = (13, 179, 118)

        found = helper.find_reward_confirm(img, WIDTH, HEIGHT)

        self.assertIsNotNone(found)
        cx, cy, count = found
        self.assertAlmostEqual(cx, 600, delta=2)
        self.assertAlmostEqual(cy, 965, delta=2)
        self.assertEqual(count, 360 * 50)

    def test_small_green_blob_is_not_a_confirm_button(self):
        img = blank_screen()
        img[930:960, 600:630] = (13, 179, 118)

        self.assertIsNone(helper.find_reward_confirm(img, WIDTH, HEIGHT))

    def test_leftmost_card_is_chosen_when_all_cards_glow_together(self):
        """三張卡的發光把 x 投影連在一起時，仍要點最左邊那張，不是中間那張。"""
        img = blank_screen()
        cyan = (80, 160, 255)
        centres = (500, 640, 780)
        for cx in centres:
            img[350:600, cx - 60:cx - 57] = cyan   # 左邊框
            img[350:600, cx + 57:cx + 60] = cyan   # 右邊框
        img[480:500, 440:840] = (70, 140, 210)    # 連接三張卡的亮色光暈

        found = helper.find_reward_left_card(img, WIDTH, HEIGHT)

        self.assertIsNotNone(found)
        self.assertAlmostEqual(found[0], centres[0], delta=5)


class SkipAnimationTargetTest(unittest.TestCase):
    def test_skip_animation_text_is_targeted(self):
        for text in ("跳過動畫", "跳过动画"):
            best = None
            for prio, words, _odx, _ody in helper.TARGETS:
                score = max(helper.coverage(text, word) for word in words)
                if score >= helper.MIN_SCORE and (best is None or prio < best[0]):
                    best = (prio, score)
            self.assertIsNotNone(best, text)
            self.assertEqual(best[0], 1, text)

    def test_short_ocr_result_still_reaches_threshold(self):
        # 實際 OCR 可能漏掉最後一字；前三字仍應達到 0.75。
        score = max(helper.coverage("跳過動", word) for _p, words, _x, _y in helper.TARGETS for word in words)
        self.assertGreaterEqual(score, helper.MIN_SCORE)

    def test_unrelated_animation_word_does_not_trigger_skip(self):
        score = max(helper.coverage("動畫", word) for _p, words, _x, _y in helper.TARGETS for word in words)
        self.assertLess(score, helper.MIN_SCORE)


if __name__ == "__main__":
    unittest.main()
