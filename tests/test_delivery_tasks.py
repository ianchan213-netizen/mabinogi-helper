# -*- coding: utf-8 -*-
"""交付類型任務（傳達）與刻印強化引導的辨識回歸測試。"""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import mabinogi_helper as helper


def item(text, cx, cy, score=0.9, half_w=60, half_h=14):
    box = [(cx - half_w, cy - half_h), (cx + half_w, cy - half_h),
           (cx + half_w, cy + half_h), (cx - half_w, cy + half_h)]
    return (box, text, score)


WIDTH, HEIGHT = 1225, 979


def transmit_base():
    return [
        item("傳達", 77, 60),
        item("長按道具可確認詳細資訊", 985, 132),
        item("皮革頭盔", 383, 310),
        item("01/1", 396, 274),
        item("傳達", 383, 458),
        item("自動放入", 249, 509),
    ]


class DeliveryTest(unittest.TestCase):
    def test_ready_item_clicks_green_transmit_button(self):
        plan = helper.plan_delivery(transmit_base(), WIDTH, HEIGHT)
        self.assertEqual(plan["action"], "deliver")
        self.assertAlmostEqual(plan["xy"][0], 383, delta=5)
        self.assertAlmostEqual(plan["xy"][1], 458, delta=5)

    def test_confirm_popup_clicks_confirm_even_when_ocr_only_reads_one_char(self):
        res = transmit_base() + [
            item("將交付裝備。", 610, 766),
            item("交付時，刻印在裝備上的符文也會一併消失。", 610, 806),
            item("仍要交付？", 612, 828),
            item("取消", 512, 906),
            item("確", 700, 906),
        ]
        plan = helper.plan_delivery(res, WIDTH, HEIGHT)
        self.assertEqual(plan["action"], "confirm")
        self.assertAlmostEqual(plan["xy"][0], 700, delta=5)
        self.assertAlmostEqual(plan["xy"][1], 906, delta=5)

    def test_equipped_warning_returns_equipped(self):
        res = [item(text, 77, 60) for text in ("傳達",)] + [
            item("配戴中的道具無法交付。", 610, 81),
            item("皮甲頭盔", 383, 310),
            item("0/1", 400, 274),
            item("傳達", 383, 457),
            item("★3神秘的", 828, 223),
            item("皮革頭盔", 829, 236),
        ]
        self.assertEqual(helper.plan_delivery(res, WIDTH, HEIGHT)["action"], "equipped")

    def test_incomplete_count_picks_top_item_from_right_list(self):
        res = [
            item("伝達", 77, 60),   # OCR 可能讀成簡體／異體字
            item("0/1", 400, 274),
            item("傳達", 383, 457),
            item("129", 819, 164),
            item("★3神秘的", 828, 223),
            item("皮革頭盔", 829, 236),
            item("長按道具可確認詳細資訊", 985, 132),
        ]
        plan = helper.plan_delivery(res, WIDTH, HEIGHT)
        self.assertEqual(plan["action"], "pick")
        self.assertAlmostEqual(plan["xy"][0], 819, delta=5)
        self.assertAlmostEqual(plan["xy"][1], 164, delta=5)

    def test_old_dialogue_text_is_not_mistaken_for_delivery_screen(self):
        res = [item("與奈麗絲對話", 900, 200), item("傳達", 500, 300)]
        self.assertIsNone(helper.plan_delivery(res, WIDTH, HEIGHT))

    def test_multi_item_fraction_any_incomplete_requires_pick(self):
        res = transmit_base() + [item("1/2", 396, 300)]
        self.assertEqual(helper.plan_delivery(res, WIDTH, HEIGHT)["action"], "pick")


class EnhanceGuideTest(unittest.TestCase):
    def test_finds_green_enhance_button_even_with_simplified_ocr(self):
        res = [item("刻印強化", 100, 60), item("强化+1", 1027, 935)]
        found = helper.find_enhance_button(res, np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8), WIDTH, HEIGHT)
        self.assertEqual(found, (1027, 935))

    def test_dialogue_mentioning_enhancement_is_not_the_button(self):
        res = [item("順帶一提，刻印強化需要符文碎片。", 500, 125),
               item("強化成功", 600, 104)]
        self.assertIsNone(helper.find_enhance_button(res, np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8), WIDTH, HEIGHT))

    def test_green_button_fallback_when_text_not_recognized(self):
        img = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
        # _color_blob 用 BGR：亮綠色長條
        img[920:950, 850:1100] = (120, 200, 60)
        res = [item("刻印強化", 100, 60)]
        found = helper.find_enhance_button(res, img, WIDTH, HEIGHT)
        self.assertIsNotNone(found)
        self.assertAlmostEqual(found[0], 975, delta=5)
        self.assertAlmostEqual(found[1], 935, delta=5)

    def test_enhance_text_outside_button_zone_is_ignored(self):
        # 實測進出副本的過場 OCR 曾在左上角誤讀出「強化+1」，不能因此送點擊。
        res = [item("強化+1", 57, 236)]
        self.assertIsNone(helper.find_enhance_button(
            res, np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8), WIDTH, HEIGHT))


class DungeonClearScreenTest(unittest.TestCase):
    def test_dungeon_clear_title_clicks_center_continue(self):
        res = [item("地下城通關！", 610, 178)]
        hit = helper.match_screen_rule(res)
        self.assertIsNotNone(hit)
        self.assertAlmostEqual(hit[0], 0.5, places=3)
        self.assertAlmostEqual(hit[1], 0.902, places=3)

    def test_mission_clear_rule_still_wins_for_quest_screen(self):
        res = [item("任務通關！！！", 500, 180)]
        hit = helper.match_screen_rule(res)
        self.assertAlmostEqual(hit[0], 0.456, places=3)

    def test_loot_screen_with_ocr_missed_character_clicks_repeat_button(self):
        # 實測 OCR 把「發現的戰利品」讀成「發現的利品」；這是暗底卡片，不能誤判升級獎勵。
        res = [item("發現的利品", 500, 480), item("再次挑戰", 620, 930)]
        self.assertTrue(helper.has_any(res, helper.REWARD_EXCLUDE_TRIGGERS))
        hit = helper.match_screen_rule(res)
        self.assertIsNotNone(hit)
        self.assertAlmostEqual(hit[0], 0.497, places=3)
        self.assertAlmostEqual(hit[1], 0.903, places=3)

    def test_actual_levelup_reward_is_not_excluded(self):
        res = [item("請選擇升級獎勵", 500, 150)]
        self.assertFalse(helper.has_any(res, helper.REWARD_EXCLUDE_TRIGGERS))


if __name__ == "__main__":
    unittest.main()
