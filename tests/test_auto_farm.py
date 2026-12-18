# -*- coding: utf-8 -*-
"""卡等自動刷副本（半自動）的辨識回歸測試，不需要遊戲畫面。"""
import os
import sys
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import mabinogi_helper as helper


def ocr_item(text, cx, cy, score=0.9, half_w=60, half_h=14):
    box = [(cx - half_w, cy - half_h), (cx + half_w, cy - half_h),
           (cx + half_w, cy + half_h), (cx - half_w, cy + half_h)]
    return (box, text, score)


def dungeon_page(level_text="Lv.45 建議", floor_text="北方廢墟 1層1區"):
    return [
        ocr_item(floor_text, 600, 60),
        ocr_item(level_text, 500, 180),
        ocr_item("一般", 620, 120),
        ocr_item("困難", 700, 120),
        ocr_item("非常困難", 800, 120),
        ocr_item("10 進入", 1000, 900),
    ]


class LevelGateTest(unittest.TestCase):
    def test_reads_target_level_from_right_side_quest_tracker(self):
        res = [ocr_item("達成55級", 900, 300)]
        self.assertEqual(helper.find_level_gate(res, 1000), 55)

    def test_simplified_text_and_spaces_also_work(self):
        res = [ocr_item("达成 55 级", 900, 300)]
        self.assertEqual(helper.find_level_gate(res, 1000), 55)

    def test_ignores_text_on_the_left_side(self):
        res = [ocr_item("達成55級", 100, 300)]
        self.assertIsNone(helper.find_level_gate(res, 1000))

    def test_ignores_unrelated_numbers(self):
        res = [ocr_item("冒險家的上進心", 900, 300), ocr_item("22/297", 900, 500)]
        self.assertIsNone(helper.find_level_gate(res, 1000))

    def test_dark_tracker_line_is_recovered_from_upscaled_right_crop(self):
        # 實機 1225x979 截圖上整張 OCR 漏掉「達成34級」，裁切放大後讀成「經成34级」。
        img = np.zeros((979, 1225, 3), dtype=np.uint8)
        fake = [ocr_item("經成34级", 100, 60, score=0.87)]
        with mock.patch.object(helper, "ocr", return_value=(fake, None)):
            self.assertEqual(helper.find_level_gate([], 1225, img), 34)


class DungeonPageTest(unittest.TestCase):
    def test_too_low_level_refuses_to_enter(self):
        plan = helper.parse_dungeon_page(dungeon_page(), 27, 1200, 960)
        self.assertEqual(plan["name"], "北方廢墟")
        self.assertEqual(plan["recommended"], 45)
        self.assertIsNone(plan["desired"])

    def test_easy_is_selected_when_it_is_the_highest_available(self):
        plan = helper.parse_dungeon_page(dungeon_page(), 45, 1200, 960)
        self.assertEqual(plan["desired"], "一般")
        self.assertEqual(plan["desired_level"], 45)
        self.assertIsNone(plan["click_xy"])

    def test_hard_is_selected_for_level_56(self):
        plan = helper.parse_dungeon_page(dungeon_page(), 56, 1200, 960)
        self.assertEqual(plan["desired"], "困難")
        self.assertEqual(plan["desired_level"], 56)
        self.assertTrue(plan["click_xy"])
        # 要點「困難」，不能點到「非常困難」
        self.assertAlmostEqual(plan["click_xy"][0], 700, delta=3)

    def test_very_hard_is_selected_for_level_64(self):
        plan = helper.parse_dungeon_page(dungeon_page(), 64, 1200, 960)
        self.assertEqual(plan["desired"], "非常困難")
        self.assertEqual(plan["desired_level"], 64)
        self.assertAlmostEqual(plan["click_xy"][0], 800, delta=3)

    def test_ocr_truncated_very_hard_label_still_works(self):
        res = [ocr_item("北方廢墟 1層1區", 600, 60), ocr_item("Lv.45 建議", 500, 180),
               ocr_item("非常困", 800, 120)]
        plan = helper.parse_dungeon_page(res, 64, 1200, 960)
        self.assertEqual(plan["desired"], "非常困難")
        self.assertAlmostEqual(plan["click_xy"][0], 800, delta=3)

    def test_overview_page_without_lv_is_left_to_old_flow(self):
        res = [ocr_item("北方廢墟", 600, 60), ocr_item("地下城", 500, 180),
               ocr_item("進入豺狼人巢穴", 1000, 900)]
        self.assertIsNone(helper.parse_dungeon_page(res, 45, 1200, 960))

    def test_deep_dungeon_is_not_auto_selected(self):
        res = dungeon_page(floor_text="艾菲深層地下城 1層1區")
        self.assertIsNone(helper.parse_dungeon_page(res, 60, 1200, 960))

    def test_second_floor_is_parsed(self):
        res = dungeon_page(level_text="Lv.54 建議", floor_text="南方廢墟 2層1區")
        plan = helper.parse_dungeon_page(res, 54, 1200, 960)
        self.assertEqual(plan["name"], "南方廢墟")
        self.assertEqual(plan["floor"], 2)
        self.assertEqual(plan["recommended"], 54)
        self.assertEqual(plan["desired"], "一般")


class SilverAndCostTest(unittest.TestCase):
    def test_cost_when_ocr_merges_price_and_label(self):
        res = [ocr_item("10進入", 1000, 930), ocr_item("20", 700, 860)]
        self.assertEqual(helper.find_entry_cost(res, 1200, 960), 10)

    def test_cost_when_ocr_splits_price_and_label(self):
        res = [ocr_item("10", 970, 930), ocr_item("進入", 1010, 930),
               ocr_item("20", 700, 930)]
        self.assertEqual(helper.find_entry_cost(res, 1200, 960), 10)

    def test_unreadable_cost_returns_none(self):
        self.assertIsNone(helper.find_entry_cost([ocr_item("進入", 1000, 930)], 1200, 960))

    def test_page_silver_is_the_rightmost_number(self):
        img = np.zeros((960, 1200, 3), dtype=np.uint8)
        res = [ocr_item("324,926", 200, 60, score=1.0), ocr_item("74", 500, 60, score=1.0)]
        with mock.patch.object(helper, "ocr", return_value=(res, None)):
            self.assertEqual(helper.read_page_silver(img), 74)

    def test_player_level_from_hud(self):
        img = np.zeros((979, 1225, 3), dtype=np.uint8)
        res = [ocr_item("回來吧古戰場", 110, 65), ocr_item("27", 55, 78, score=1.0)]
        with mock.patch.object(helper, "ocr", return_value=(res, None)):
            self.assertEqual(helper.read_player_level(img), 27)


class HighestFarmTargetTest(unittest.TestCase):
    def test_level_32_target_is_severs_floor1_hard_not_floor2_normal(self):
        level, targets = helper.best_farm_target(32)
        self.assertEqual(level, 32)
        self.assertIn(("賽維爾地下城", 1, "困難"), targets)
        self.assertNotIn(("賽維爾地下城", 2, "一般"), targets)

    def test_level_54_target_matches_reference_video(self):
        level, targets = helper.best_farm_target(54)
        self.assertEqual(level, 54)
        self.assertIn(("南方廢墟", 2, "一般"), targets)

    def test_no_dungeon_available_at_level_1(self):
        self.assertEqual(helper.best_farm_target(1), (0, []))


if __name__ == "__main__":
    unittest.main()
