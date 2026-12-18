# -*- coding: utf-8 -*-
"""
瑪奇 Mobile (PC) — 任務推進助手 v24
- 升級獎勵 → 暗底+亮色卡片找最左邊那張（不挑顏色），點完再點「確定」
  （「確定」只認底部綠色長條按鈕，避免背景亮霧被誤認為按鈕而一直猛點）
- 動畫播放時 → 點右上角「跳過動畫」
- 任務通關 → 確認；副本結算 → 離開；樓層詳情 → 右下「進入」
- 地下城入口 → 紫色按鈕（只在有「地下城/廢墟」字樣時啟用，且紫色門檻收緊）
- 道具詳情 → 綠色使用；NPC 對話 → 橙色選項；對話畫面 → 綠色選項
- 略過故事彈窗 → 點綠色「跳過」
停止：Ctrl+C，或滑鼠甩到螢幕左上角
"""
import sys, time, os, json, random
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

try:
    import ctypes
    try: ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception: ctypes.windll.user32.SetProcessDPIAware()
except Exception:
    pass

import numpy as np
import mss
import pyautogui
from rapidocr_onnxruntime import RapidOCR

WINDOW_TITLE = "瑪奇 Mobile"
POLL = 0.4
AFTER_CLICK = 0.7
MIN_CONF = 0.40
MIN_SCORE = 0.75
MAX_TEXT_LEN = 10
DUMP = False
DUMP_EVERY = 5

IDLE_BEFORE_FALLBACK = 4.0
FALLBACK_WAIT = 2.0

JITTER_PX = 3
RAND_EXTRA = 0.25
MOVE_THRESHOLD = 6.0

ORANGE_ZONE = (0.18, 0.50, 0.84, 0.99)
ORANGE_MIN_PIXELS = 300
PURPLE_ZONE = (0.55, 1.00, 0.88, 1.00)
PURPLE_MIN_PIXELS = 2000
GREEN_ZONE = (0.40, 0.60, 0.84, 0.98)
GREEN_MIN_PIXELS = 600

GREEN_TRIGGERS = ["無法交易", "无法交易", "獲得方法", "获得方法",
                  "無法販售", "无法贩卖", "無法使用保管箱", "无法使用保管箱"]
PURPLE_TRIGGERS = ["地下城", "廢墟", "废墟"]

DIALOG_TRIGGERS = ["結束對話", "结束对话"]
DIALOG_COOLDOWN = 1.8

STORY_TRIGGERS = ["對話紀錄", "对话记录", "對話記錄"]
STORY_COOLDOWN = 1.5

SKIP_CONFIRM_TRIGGERS = ["略過此故事", "略过此故事", "進入下一段", "进入下一段"]
SKIP_CONFIRM_ZONE = (0.44, 0.70, 0.40, 0.68)
SKIP_CONFIRM_FALLBACK = (0.586, 0.567)
SKIP_COOLDOWN = 1.5

REWARD_TRIGGERS = ["請選擇升級獎勵", "请选择升级奖励", "選擇升級獎勵", "选择升级奖励"]
REWARD_FALLBACK = (0.380, 0.496)
REWARD_CONFIRM_ZONE = (0.26, 0.64, 0.84, 0.99)
REWARD_CONFIRM_MIN = 800
REWARD_DARK_MAX = 60
REWARD_CARD_ZONE = (0.28, 0.98, 0.28, 0.70)

TARGETS = [
    (0, ["確認", "确认", "確定", "确定", "領取獎勵", "领取奖励", "領取", "领取",
         "接受", "立即領取", "立即领取", "全部領取", "離開", "离开", "進入", "进入"], 0, 0),
    (1, ["略過對話", "略过对话", "跳過對話", "跳过对话", "全部略過", "略過",
         "跳過動畫", "跳过动画"], 0, 0),
    (2, ["提交任務", "提交任务", "完成任務", "完成任务"], 0, 0),
    (3, ["推薦任務", "推荐任务", "推薦活動", "推荐活动", "立即前往", "前往",
         "開始", "开始", "追蹤", "追踪"], 0, 0),
]

SCREEN_RULES = [
    (["任務通關", "任务通关"], 0.456, 0.926),
    (["獲得的戰利品", "获得的战利品", "戰利品", "战利品"], 0.497, 0.903),
    (["掃蕩", "扫荡"], 0.735, 0.902),
]

pyautogui.PAUSE = 0.05
ocr = RapidOCR()
sct = mss.mss()
CALIB_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "calib.json")

def jit(v):
    return int(v + random.randint(-JITTER_PX, JITTER_PX))

def pause(base):
    time.sleep(base + random.uniform(0, RAND_EXTRA))

def find_game_window():
    try:
        import pygetwindow as gw
        cands = []
        for w in gw.getAllWindows():
            t = (w.title or "").strip()
            if WINDOW_TITLE in t and w.width > 300 and w.height > 200:
                cands.append(w)
        if cands:
            cands.sort(key=lambda x: x.width * x.height, reverse=True)
            return cands[0]
    except Exception:
        pass
    return None

def grab(rect):
    x, y, w, h = rect
    img = sct.grab({"left": x, "top": y, "width": w, "height": h})
    return np.array(img)[:, :, :3]

def clean(s):
    bad = " \t\r\n\u3000·.,，。!！?？:：;；'\"“”‘’()（）[]【】<>《》-—–_/\\|→+♦◆"
    return "".join(ch for ch in str(s) if ch not in bad)

def coverage(text, word):
    a, b = clean(text), clean(word)
    if not a or not b:
        return 0.0
    if len(a) > MAX_TEXT_LEN:
        return 0.0
    if b in a:
        if len(b) <= 2 and len(a) > 4:
            return 0.0
        return 1.0
    if len(b) < 2 or len(a) > len(b) + 4:
        return 0.0
    hit = sum(1 for ch in b if ch in a)
    return hit / len(b)

def has_any(res, words):
    for box, text, score in (res or []):
        if score < MIN_CONF:
            continue
        a = clean(text)
        for w_ in words:
            if clean(w_) in a:
                return True
    return False

def match_screen_rule(res):
    for box, text, score in (res or []):
        if score < MIN_CONF:
            continue
        a = clean(text)
        for words, rx, ry in SCREEN_RULES:
            for w_ in words:
                if clean(w_) in a:
                    return (rx, ry, text)
    return None

def find_word_center(res, words):
    for box, text, score in (res or []):
        if score < MIN_CONF:
            continue
        if any(clean(w_) in clean(text) for w_ in words):
            cx = sum(p[0] for p in box) / 4.0
            cy = sum(p[1] for p in box) / 4.0
            return (int(cx), int(cy), text)
    return None

def find_short_word(res, words):
    targets = [clean(w_) for w_ in words]
    for box, text, score in (res or []):
        if score < MIN_CONF:
            continue
        a = clean(text)
        if len(a) <= 3 and a in targets:
            cx = sum(p[0] for p in box) / 4.0
            cy = sum(p[1] for p in box) / 4.0
            return (int(cx), int(cy), text)
    return None

def _bright_mask(r, g, b):
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    return (mx > 110) & ((mx - mn) > 45)

def _color_blob(img, wd, hg, zone, mask_fn, min_pixels):
    x1, x2 = int(wd * zone[0]), int(wd * zone[1])
    y1, y2 = int(hg * zone[2]), int(hg * zone[3])
    roi = img[y1:y2, x1:x2].astype(np.int16)
    b = roi[:, :, 0]; g = roi[:, :, 1]; r = roi[:, :, 2]
    mask = mask_fn(r, g, b)
    cnt = int(mask.sum())
    if cnt < min_pixels:
        return None
    ys, xs = np.where(mask)
    return (int(xs.mean()) + x1, int(ys.mean()) + y1, cnt)

def find_bright(img, wd, hg, zone, min_pixels):
    return _color_blob(img, wd, hg, zone, _bright_mask, min_pixels)

def find_orange(img, wd, hg):
    return _color_blob(img, wd, hg, ORANGE_ZONE,
                       lambda r, g, b: (r > 150) & (g > 80) & (b < 110)
                                       & ((r - b) > 70) & ((r - g) > 25),
                       ORANGE_MIN_PIXELS)

def find_purple(img, wd, hg):
    # 收緊：只認「很藍、很亮」的按鈕紫，地板/天空都不合格
    return _color_blob(img, wd, hg, PURPLE_ZONE,
                       lambda r, g, b: (b > 170) & ((b - r) > 60)
                                       & ((b - g) > 70) & (r > 60),
                       PURPLE_MIN_PIXELS)

def find_green(img, wd, hg):
    return _color_blob(img, wd, hg, GREEN_ZONE,
                       lambda r, g, b: (g > 120) & ((g - r) > 40) & ((g - b) > 30),
                       GREEN_MIN_PIXELS)

def find_reward_confirm(img, wd, hg):
    """升級獎勵的「確定」：只認底部中央的綠色長條按鈕。

    不能沿用 find_bright（亮色）判斷：升級獎勵背景底部常有偏藍的亮霧，
    會被當成「確定」按鈕而不斷點擊，真正的卡片反而永遠沒被選到。
    """
    z = REWARD_CONFIRM_ZONE
    x1, x2 = int(wd * z[0]), int(wd * z[1])
    y1, y2 = int(hg * z[2]), int(hg * z[3])
    roi = img[y1:y2, x1:x2].astype(np.int16)
    b = roi[:, :, 0]; g = roi[:, :, 1]; r = roi[:, :, 2]
    mask = (g > 120) & ((g - r) > 40) & ((g - b) > 30)
    cnt = int(mask.sum())
    if cnt < REWARD_CONFIRM_MIN:
        return None
    ys, xs = np.where(mask)
    bw = int(xs.max() - xs.min() + 1)
    bh = int(ys.max() - ys.min() + 1)
    # 按鈕是寬扁的橫向長條，排除零散綠色光點
    if bw < wd * 0.15 or bh < hg * 0.02 or bw < bh * 2:
        return None
    return (int(xs.mean()) + x1, int(ys.mean()) + y1, cnt)

def find_reward_left_card(img, wd, hg):
    try:
        z = REWARD_CARD_ZONE
        x1, x2 = int(wd * z[0]), int(wd * z[1])
        y1, y2 = int(hg * z[2]), int(hg * z[3])
        roi = img[y1:y2, x1:x2].astype(np.int16)
        b = roi[:, :, 0]; g = roi[:, :, 1]; r = roi[:, :, 2]
        mask = _bright_mask(r, g, b)
        if int(mask.sum()) < 500:
            return None
        # 卡片左右邊框是又高又亮的直線，column 投影會形成高峰。
        # 不能只看 x 座標的空隙：三張卡的發光常黏在一起，會被當成一張而點到中間卡。
        cols = mask.sum(axis=0)
        th = float(cols.max()) * 0.5
        nz = np.nonzero(cols >= th)[0]
        if len(nz) == 0:
            return None
        segs = []
        st = pr = int(nz[0])
        for c in nz[1:]:
            c = int(c)
            if c - pr > 3:
                segs.append((st, pr)); st = c
            pr = c
        segs.append((st, pr))
        edges = []
        for s, e in segs:
            wts = cols[s:e + 1].astype(np.float64)
            edges.append(float((np.arange(s, e + 1) * wts).sum() / wts.sum()) + x1)
        # 最左邊那張卡：第一個強邊 + 它右側第一個強邊；中點就是卡片中心。
        pair = None
        for i in range(len(edges) - 1):
            if edges[i + 1] - edges[i] >= wd * 0.04:
                pair = (edges[i], edges[i + 1]); break
        if pair is None:
            return None
        left, right = pair
        sub = mask[:, max(0, int(round(left - x1))):int(round(right - x1)) + 1]
        ys, xs = np.where(sub)
        if len(xs) == 0:
            return None
        cx = float(xs.mean()) + int(round(left))
        cy = float(ys.mean()) + y1
        return (int(cx), int(cy))
    except Exception:
        return None

def is_reward_screen(img, wd, hg):
    try:
        if float(img[::16, ::16, :].mean()) > REWARD_DARK_MAX:
            return False
        top = img[int(hg * 0.05):int(hg * 0.20), :, :]
        if float(top.mean()) > 30:
            return False
        return find_reward_left_card(img, wd, hg) is not None
    except Exception:
        return False

def load_or_calibrate(win):
    if os.path.exists(CALIB_FILE):
        try:
            with open(CALIB_FILE, "r", encoding="utf-8") as f:
                d = json.load(f)
            rel = (float(d["x"]), float(d["y"]))
            print("已讀取校準：rel = (%.4f, %.4f)" % rel)
            return rel
        except Exception:
            pass
    if not win:
        return (0.92, 0.28)
    print("")
    print("========== 校準（只做一次）==========")
    print("1. 把滑鼠移到遊戲畫面右邊的『任務追蹤條目』上（停在上面，不要點）")
    print("2. 回到這個黑色視窗，按 Enter")
    try:
        input()
    except Exception:
        pass
    mx, my = pyautogui.position()
    rel = ((mx - win.left) / float(win.width), (my - win.top) / float(win.height))
    print("→ 相對位置 rel = (%.4f, %.4f)" % rel)
    try:
        with open(CALIB_FILE, "w", encoding="utf-8") as f:
            json.dump({"x": rel[0], "y": rel[1]}, f)
    except Exception:
        pass
    return rel

def main():
    win = find_game_window()
    if win:
        print("鎖定視窗：%s   left=%d top=%d w=%d h=%d"
              % (win.title, win.left, win.top, win.width, win.height))
        try: win.activate()
        except Exception: pass
        time.sleep(0.5)
    else:
        print("⚠ 找不到標題含「%s」的視窗" % WINDOW_TITLE)
        return

    rel = load_or_calibrate(win)

    print("3 秒後開始，請切回遊戲視窗…")
    for i in (3, 2, 1):
        print(i); time.sleep(1)
    try: win.activate()
    except Exception: pass
    time.sleep(0.3)
    print("開始！停止：Ctrl+C，或滑鼠甩到左上角")

    n = 0
    last_action = time.time()
    dialog_cd = 0.0
    story_cd = 0.0
    skip_cd = 0.0
    purple_cd = 0.0
    green_cd = 0.0
    reward_cd = 0.0
    reward_pending_until = 0.0
    prev_small = None

    while True:
        try:
            n += 1
            if n % 20 == 1:
                w = find_game_window()
                if w:
                    win = w
            x, y, wd, hg = win.left, win.top, win.width, win.height

            img = grab((x, y, wd, hg))

            small = img[::32, ::32, :].astype(np.int16)
            moving = False
            if prev_small is not None and prev_small.shape == small.shape:
                diff = float(np.abs(small - prev_small).mean())
                moving = diff > MOVE_THRESHOLD
            prev_small = small
            if moving:
                last_action = time.time()

            try:
                res, _ = ocr(img)
            except Exception as e:
                print("OCR 出錯，重試中:", repr(e)[:120])
                time.sleep(0.6)
                continue

            if DUMP and n % DUMP_EVERY == 0:
                print("辨識到:", [r[1] for r in (res or [])])

            # 1) 畫面規則
            sr = match_screen_rule(res)
            if sr:
                rx, ry, trig = sr
                px, py = jit(x + wd * rx), jit(y + hg * ry)
                print("→ 畫面「%s」→ 點底部按鈕 @(%d,%d)" % (trig, px, py))
                pyautogui.click(px, py)
                last_action = time.time()
                pause(AFTER_CLICK)
                continue

            # 2) 升級獎勵畫面
            if time.time() >= reward_cd:
                is_reward = has_any(res, REWARD_TRIGGERS) or (not moving and is_reward_screen(img, wd, hg))
                if is_reward:
                    cb = find_reward_confirm(img, wd, hg)
                    if cb:
                        px, py = jit(cb[0] + x), jit(cb[1] + y)
                        print("→ 升級獎勵：點「確定」@(%d,%d) 像素=%d" % (px, py, cb[2]))
                        reward_pending_until = 0.0
                    else:
                        lc = find_reward_left_card(img, wd, hg)
                        if lc:
                            px, py = jit(lc[0] + x), jit(lc[1] + y)
                            print("→ 升級獎勵：點左邊卡片 @(%d,%d)" % (px, py))
                        else:
                            px = jit(x + wd * REWARD_FALLBACK[0])
                            py = jit(y + hg * REWARD_FALLBACK[1])
                            print("→ 升級獎勵：點左卡(固定) @(%d,%d)" % (px, py))
                        reward_pending_until = time.time() + 6.0
                    pyautogui.click(px, py)
                    last_action = time.time()
                    reward_cd = time.time() + 1.8
                    pause(AFTER_CLICK)
                    continue

            # 2.5) 剛點完卡片 → 等「確定」
            if time.time() < reward_pending_until:
                cb = find_reward_confirm(img, wd, hg)
                if cb:
                    px, py = jit(cb[0] + x), jit(cb[1] + y)
                    print("→ 升級獎勵：點「確定」@(%d,%d) 像素=%d" % (px, py, cb[2]))
                    pyautogui.click(px, py)
                    reward_pending_until = 0.0
                    last_action = time.time()
                    reward_cd = time.time() + 1.2
                    pause(AFTER_CLICK)
                    continue

            # 3) 紫色按鈕（只在有「地下城/廢墟」時才啟用）
            if time.time() >= purple_cd and has_any(res, PURPLE_TRIGGERS):
                pu = find_purple(img, wd, hg)
                if pu:
                    px, py = jit(pu[0] + x), jit(pu[1] + y)
                    print("→ 紫色按鈕 @(%d,%d) 像素=%d" % (px, py, pu[2]))
                    pyautogui.click(px, py)
                    last_action = time.time()
                    purple_cd = time.time() + 1.6
                    pause(AFTER_CLICK)
                    continue

            # 4) 道具詳情 → 綠色「使用」
            if time.time() >= green_cd and has_any(res, GREEN_TRIGGERS):
                gr = find_green(img, wd, hg)
                if gr:
                    px, py = jit(gr[0] + x), jit(gr[1] + y)
                    print("→ 道具「使用」綠色按鈕 @(%d,%d) 像素=%d" % (px, py, gr[2]))
                    pyautogui.click(px, py)
                    last_action = time.time()
                    green_cd = time.time() + 1.6
                    pause(AFTER_CLICK)
                    continue
                sw = find_short_word(res, ["使用"])
                if sw:
                    px, py = jit(sw[0] + x), jit(sw[1] + y)
                    print("→ 道具「使用」文字按鈕 @(%d,%d)" % (px, py))
                    pyautogui.click(px, py)
                    last_action = time.time()
                    green_cd = time.time() + 1.6
                    pause(AFTER_CLICK)
                    continue

            # 5) NPC 對話 → 橙色任務選項
            if time.time() >= dialog_cd and has_any(res, DIALOG_TRIGGERS):
                co = find_orange(img, wd, hg)
                if co:
                    px, py = jit(co[0] + x), jit(co[1] + y)
                    print("→ 對話選項（橙色）@(%d,%d) 像素=%d" % (px, py, co[2]))
                    pyautogui.click(px, py)
                    last_action = time.time()
                    dialog_cd = time.time() + DIALOG_COOLDOWN
                    pause(AFTER_CLICK)
                    continue
                db = find_word_center(res, ["介紹", "介绍"])
                if db:
                    px, py = jit(db[0] + x), jit(db[1] + y)
                    print("→ 對話選項（文字）[%s] @(%d,%d)" % (db[2], px, py))
                    pyautogui.click(px, py)
                    last_action = time.time()
                    dialog_cd = time.time() + DIALOG_COOLDOWN
                    pause(AFTER_CLICK)
                    continue
                eb = find_word_center(res, DIALOG_TRIGGERS)
                if eb:
                    px, py = jit(eb[0] + x), jit(eb[1] + y)
                    print("→ 沒有任務選項，點「結束對話」@(%d,%d)" % (px, py))
                    pyautogui.click(px, py)
                    last_action = time.time()
                    dialog_cd = time.time() + DIALOG_COOLDOWN
                    pause(AFTER_CLICK)
                    continue

            # 5.5) 對話畫面（左上「對話紀錄」）→ 底部綠色選項按鈕
            if time.time() >= story_cd and has_any(res, STORY_TRIGGERS):
                st = find_green(img, wd, hg)
                if st:
                    px, py = jit(st[0] + x), jit(st[1] + y)
                    print("→ 對話選項（綠色）@(%d,%d) 像素=%d" % (px, py, st[2]))
                    pyautogui.click(px, py)
                    last_action = time.time()
                    story_cd = time.time() + STORY_COOLDOWN
                    pause(AFTER_CLICK)
                    continue

            # 5.6) 「略過故事」確認彈窗 → 點綠色「跳過」
            if time.time() >= skip_cd and has_any(res, SKIP_CONFIRM_TRIGGERS):
                sb = find_bright(img, wd, hg, SKIP_CONFIRM_ZONE, 800)
                if sb:
                    px, py = jit(sb[0] + x), jit(sb[1] + y)
                    print("→ 略過故事：點「跳過」@(%d,%d) 像素=%d" % (px, py, sb[2]))
                else:
                    px = jit(x + wd * SKIP_CONFIRM_FALLBACK[0])
                    py = jit(y + hg * SKIP_CONFIRM_FALLBACK[1])
                    print("→ 略過故事：點「跳過」(固定) @(%d,%d)" % (px, py))
                pyautogui.click(px, py)
                last_action = time.time()
                skip_cd = time.time() + SKIP_COOLDOWN
                pause(AFTER_CLICK)
                continue

            # 6) 一般文字目標
            best = None
            for box, text, score in (res or []):
                if score < MIN_CONF:
                    continue
                for prio, words, odx, ody in TARGETS:
                    s = max(coverage(text, wd_) for wd_ in words)
                    if s >= MIN_SCORE:
                        if best is None or prio < best[0] or (prio == best[0] and s > best[1]):
                            best = (prio, s, box, text, odx, ody)
                        break

            if best is None:
                idle = time.time() - last_action
                if (not moving) and idle >= IDLE_BEFORE_FALLBACK:
                    px = jit(x + wd * rel[0])
                    py = jit(y + hg * rel[1])
                    print("→ 畫面靜止 %.0f 秒，點任務追蹤 @(%d,%d)" % (idle, px, py))
                    pyautogui.click(px, py)
                    last_action = time.time()
                    pause(FALLBACK_WAIT)
                else:
                    time.sleep(POLL + random.uniform(0, 0.12))
                continue

            _, s, box, text, odx, ody = best
            cx = jit(int(sum(p[0] for p in box) / 4) + x + odx)
            cy = jit(int(sum(p[1] for p in box) / 4) + y + ody)
            print("→ 點擊 [%s] @(%d,%d) score=%.2f" % (text, cx, cy, s))
            pyautogui.click(cx, cy)
            last_action = time.time()
            pause(AFTER_CLICK)

        except KeyboardInterrupt:
            print("已停止")
            break
        except Exception as e:
            print("出錯（繼續）:", repr(e)[:120])
            time.sleep(1.0)

if __name__ == "__main__":
    main()
