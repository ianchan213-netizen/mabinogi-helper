# -*- coding: utf-8 -*-
"""
瑪奇 Mobile (PC) — 任務推進助手 v31（卡等刷本實機修正）
- 升級獎勵 → 暗底+亮色卡片找最左邊那張（不挑顏色），點完再點「確定」
  （「確定」只認底部綠色長條按鈕，避免背景亮霧被誤認為按鈕而一直猛點）
- 動畫播放時 → 點右上角「跳過動畫」
- 同一位置連續點擊仍沒進展、而且該位置被其他視窗蓋住時 → 自動把遊戲切回前景重新辨識
- 交付類型任務（「傳達」畫面）→ 自動選取道具／按傳達／確認交付；需要解除配戴時會提示
- 刻印強化引導 → 自動按右下角綠色「強化+1」按鈕
- 主線卡等級時 → 半自動刷副本：主線要求「達成XX級」就進入刷本模式，
  等你手動打開副本關卡頁後，自動選最高可打難度 → 進入 → 打完 → 再進，
  升到目標等級就停止（重新啟動 run.bat 回到一般主線流程）
- 任務通關 → 確認；副本結算 → 離開；樓層詳情 → 右下「進入」
- 地下城入口 → 紫色按鈕（只在有「地下城/廢墟」字樣時啟用，且紫色門檻收緊）
- 道具詳情 → 綠色使用；NPC 對話 → 橙色選項；對話畫面 → 綠色選項
- 略過故事彈窗 → 點綠色「跳過」
停止：Ctrl+C（前景模式也可把滑鼠甩到螢幕左上角）
"""
import sys, time, os, json, random, re
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

try:
    import ctypes
    import ctypes.wintypes as wintypes
    try: ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception: ctypes.windll.user32.SetProcessDPIAware()
except Exception:
    pass

import numpy as np
import mss
import pyautogui
from rapidocr_onnxruntime import RapidOCR
from PIL import Image as PILImage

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

# ===================== 不搶前景的點擊模式 =====================
# 實測：這款 Unity 遊戲用「真實游標位置」判斷點擊，只送 PostMessage 不移動游標會點不到目標。
# True = 快速借用模式：每次點擊把游標瞬移到目標、送出滑鼠事件後「立刻移回原位」，
#        其餘時間滑鼠完全自由；不會把遊戲切前景。每次約借用 0.2 秒。
# 遊戲視窗必須留在螢幕畫面上（不能被其他視窗遮住），mss 才抓得到遊戲畫面。
# 設 False = 舊版前景模式（pyautogui.click，游標會留在點擊位置）。
BACKGROUND_INPUT = True
BACKGROUND_CLICK_HOLD = 0.06
CURSOR_BORROW_SETTLE = 0.15
WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
MK_LBUTTON = 0x0001
VK_LBUTTON = 0x01
VK_RBUTTON = 0x02

# 卡住自救：同一位置在 10 秒內連續點到第 3 次，且該點被其他視窗遮住 → 強制切回遊戲前景。
CLICK_REPEAT_PX = 24
CLICK_REPEAT_MAX_GAP = 10.0
STUCK_REPEAT_THRESHOLD = 3
FOREGROUND_RETRY_COOLDOWN = 8.0
_click_streak = {"x": 0, "y": 0, "count": 0, "time": 0.0, "last_foreground_try": 0.0}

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
# 戰利品清單也是暗底＋亮卡片，不能被當成「升級獎勵」一直點卡片。
# 實測 OCR 會把「發現的戰利品」讀成「發現的利品」；裝備比較頁則有耐久度／配戴中等字。
REWARD_EXCLUDE_TRIGGERS = ["利品", "耐久度", "配戴中", "可配戴寶石",
                           "再次挑戰", "再次挑战", "前往下一個層", "前往下一个层"]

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
    (["地下城通關", "地下城通关"], 0.500, 0.902),
    (["獲得的戰利品", "获得的战利品", "發現的戰利品", "发现的战利品",
      "發現的利品", "发现的利品", "戰利品", "战利品"], 0.497, 0.903),
    (["掃蕩", "扫荡"], 0.735, 0.902),
]

# ===================== 卡等自動刷副本（半自動） =====================
AUTO_FARM = True          # False = 完全停用卡等刷副本
FARM_MAX_RUNS = 30        # 一次卡等最多自動進幾場（避免銀幣花光；0 = 不限）
FARM_DEFAULT_COST = 10    # 讀不到「xx 進入」的費用時，用來檢查銀幣的預設值
# 靜態等級表只能當參考：實測 Lv.33 時遊戲用「推薦」標記的是賽維爾 1層2區 困難（畫面 Lv.32 建議），
# 和靜態表推算的 Lv.33 不同。難度以遊戲畫面的「推薦」與 Lv.xx 建議為準。
FARM_REQUIRE_HIGHEST = False
FARM_DIFF_COOLDOWN = 1.8  # 點完難度後等畫面更新
FARM_LEVEL_CHECK_EVERY = 3.0
FARM_STATUS_EVERY = 12.0
FARM_TIERS = ["非常困難", "困難", "一般"]
FARM_DIFFICULTY_ALIASES = {
    "非常困難": ("非常困難", "非常困难", "非常困", "非常"),
    "困難": ("困難", "困难"),
    "一般": ("一般",),
}
DUNGEON_ALIASES = [
    ("艾菲地下城", "艾菲"),
    ("賽維爾地下城", "賽維爾"),
    ("萊比地下城", "萊比"),
    ("瑪斯地下城", "瑪斯"),
    ("北方廢墟", "北方"),
    ("南方廢墟", "南方"),
]
# 一般副本的建議等級（社群整理，台服/韓服可能略有不同；請以遊戲畫面為準）。
# 只會選「建議等級 <= 目前等級」的最高難度，不會挑比角色高的難度。
DUNGEON_LEVELS = {
    ("艾菲地下城", 1): {"一般": 7, "困難": 25, "非常困難": 50},
    ("艾菲地下城", 2): {"一般": 11, "困難": 27, "非常困難": 51},
    ("賽維爾地下城", 1): {"一般": 19, "困難": 32, "非常困難": 55},
    ("賽維爾地下城", 2): {"一般": 22, "困難": 33, "非常困難": 56},
    ("萊比地下城", 1): {"一般": 24, "困難": 40, "非常困難": 60},
    ("萊比地下城", 2): {"一般": 29, "困難": 41, "非常困難": 61},
    ("瑪斯地下城", 1): {"一般": 35, "困難": 48, "非常困難": 62},
    ("瑪斯地下城", 2): {"一般": 42, "困難": 49, "非常困難": 63},
    ("北方廢墟", 1): {"一般": 45, "困難": 56, "非常困難": 64},
    ("北方廢墟", 2): {"一般": 47, "困難": 57, "非常困難": 64},
    ("南方廢墟", 1): {"一般": 53, "困難": 58, "非常困難": 65},
    ("南方廢墟", 2): {"一般": 54, "困難": 59, "非常困難": 65},
}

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

def _make_mouse_lparam(x, y):
    return (int(x) & 0xFFFF) | ((int(y) & 0xFFFF) << 16)

def _client_mouse_lparam(hwnd, screen_x, screen_y):
    """螢幕座標 → 遊戲視窗 client 座標 → WM_MOUSE 的 lParam（低16位 x、高16位 y）。"""
    pt = wintypes.POINT(int(screen_x), int(screen_y))
    if not ctypes.windll.user32.ScreenToClient(hwnd, ctypes.byref(pt)):
        raise RuntimeError("ScreenToClient 失敗")
    return _make_mouse_lparam(pt.x, pt.y), int(pt.x), int(pt.y)

def _wait_user_mouse_released(max_wait=1.5):
    """使用者正按住滑鼠（拖曳／選取）時先不要搶游標，最多等 max_wait 秒。"""
    u = ctypes.windll.user32
    t0 = time.time()
    while time.time() - t0 < max_wait:
        if not (u.GetAsyncKeyState(VK_LBUTTON) & 0x8000 or u.GetAsyncKeyState(VK_RBUTTON) & 0x8000):
            return
        time.sleep(0.05)

def cursor_borrow_click(win, screen_x, screen_y):
    """游標瞬移到目標 → 同步送出點擊 → 立刻移回原本位置。

    實測這款 Unity 遊戲會用真實游標位置判定滑鼠點擊，純 PostMessage 不移動游標沒用。
    SendMessage 是同步的，確定遊戲處理完 down/up 才把游標歸位。
    """
    hwnd = getattr(win, "_hWnd", None)
    if not hwnd:
        raise RuntimeError("找不到遊戲視窗代碼（hwnd）")
    lp, _cx, _cy = _client_mouse_lparam(hwnd, screen_x, screen_y)
    u = ctypes.windll.user32
    old = wintypes.POINT()
    if not u.GetCursorPos(ctypes.byref(old)):
        raise RuntimeError("GetCursorPos 失敗")
    _wait_user_mouse_released()
    target_x, target_y = int(screen_x), int(screen_y)
    moved = (old.x != target_x or old.y != target_y)
    try:
        if moved:
            if not u.SetCursorPos(target_x, target_y):
                raise RuntimeError("SetCursorPos 失敗")
            time.sleep(CURSOR_BORROW_SETTLE)  # 等遊戲更新到新游標位置
        u.SendMessageW(hwnd, WM_MOUSEMOVE, 0, lp)
        u.SendMessageW(hwnd, WM_LBUTTONDOWN, MK_LBUTTON, lp)
        time.sleep(BACKGROUND_CLICK_HOLD)
        u.SendMessageW(hwnd, WM_LBUTTONUP, 0, lp)
    finally:
        if moved:
            u.SetCursorPos(old.x, old.y)  # 立刻歸位

def _is_click_point_covered(win, screen_x, screen_y):
    """螢幕上這個點是不是被別的視窗（不是遊戲）蓋住了。"""
    hwnd = getattr(win, "_hWnd", None)
    if not hwnd:
        return False
    try:
        u = ctypes.windll.user32
        h = u.WindowFromPoint(wintypes.POINT(int(screen_x), int(screen_y)))
        if not h:
            return True
        root = u.GetAncestor(h, 2) or h  # GA_ROOT
        return root != hwnd
    except Exception:
        return False

def _force_game_foreground(win):
    """把遊戲視窗拉回前景；一般 SetForegroundWindow、附加前景執行緒、Alt 鍵解鎖依序嘗試。"""
    hwnd = getattr(win, "_hWnd", None)
    if not hwnd:
        return False
    u = ctypes.windll.user32
    k = ctypes.windll.kernel32
    try:
        if u.IsIconic(hwnd):
            u.ShowWindow(hwnd, 9)  # SW_RESTORE
        if u.GetForegroundWindow() == hwnd:
            return True
        try:
            win.activate()
        except Exception:
            pass
        time.sleep(0.35)
        if u.GetForegroundWindow() == hwnd:
            return True

        # Windows 的前景鎖：附加到目前前景執行緒後再 SetForegroundWindow
        fg = u.GetForegroundWindow()
        fg_tid = u.GetWindowThreadProcessId(fg, None) if fg else 0
        cur_tid = k.GetCurrentThreadId()
        attached = False
        if fg_tid and fg_tid != cur_tid:
            attached = bool(u.AttachThreadInput(cur_tid, fg_tid, True))
        try:
            u.BringWindowToTop(hwnd)
            u.SetForegroundWindow(hwnd)
        finally:
            if attached:
                u.AttachThreadInput(cur_tid, fg_tid, False)
        time.sleep(0.35)
        if u.GetForegroundWindow() == hwnd:
            return True

        # 最後手段：切換前景（某些 Windows 版本對背景程式較嚴格）
        try:
            u.SwitchToThisWindow(hwnd, True)
            time.sleep(0.35)
        except Exception:
            pass
        return u.GetForegroundWindow() == hwnd
    except Exception:
        return False

def _before_click_stuck_guard(win, screen_x, screen_y):
    """連續重複點同一位置、且該位置被別的視窗遮住時：切回遊戲前景並略過這次舊座標點擊。

    回傳 True = 可以照常點擊；False = 已觸發自救，這一輪先不要用舊的 OCR 座標點。
    """
    now = time.time()
    st = _click_streak
    same = (st["count"] and now - st["time"] <= CLICK_REPEAT_MAX_GAP and
            abs(screen_x - st["x"]) <= CLICK_REPEAT_PX and abs(screen_y - st["y"]) <= CLICK_REPEAT_PX)
    if same:
        st["count"] += 1
    else:
        st.update(x=int(screen_x), y=int(screen_y), count=1)
    st["time"] = now
    if st["count"] < STUCK_REPEAT_THRESHOLD:
        return True
    if now - st["last_foreground_try"] < FOREGROUND_RETRY_COOLDOWN:
        return True

    st["last_foreground_try"] = now
    if _is_click_point_covered(win, screen_x, screen_y):
        print("⚠ 同一位置已連續點 %d 次、該位置被其他視窗遮住 → 暫停這次點擊，強制把遊戲切回前景。"
              % st["count"])
        ok = _force_game_foreground(win)
        st["count"] = 0
        if ok:
            print("  → 已把遊戲切回前景；下一輪重新辨識畫面後再繼續。")
        else:
            print("  → 嘗試切回前景失敗（Windows 可能不允許背景程式切換焦點）；請手動點一下遊戲視窗。")
        return False
    print("⚠ 同一位置已連續點 %d 次但沒有被遮住；可能是遊戲本身卡住，繼續觀察。" % st["count"])
    st["count"] = 0
    return True

def click_at(win, screen_x, screen_y):
    if not _before_click_stuck_guard(win, screen_x, screen_y):
        return False
    if BACKGROUND_INPUT:
        cursor_borrow_click(win, screen_x, screen_y)
    else:
        pyautogui.click(screen_x, screen_y)
    return True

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

# ---------- 卡等偵測、等級／銀幣讀取、副本難度判斷 ----------
def _box_center(box):
    return (sum(p[0] for p in box) / 4.0, sum(p[1] for p in box) / 4.0)

def find_level_gate(res, wd=None, img=None):
    """右側任務追蹤若出現「達成55級」這類字樣，回傳目標等級；否則 None。

    遊戲的任務追蹤文字顏色較暗，整張 OCR 有時讀不到（例：實測「達成34級」被漏掉）。
    提供 img 時會再把右上任務區裁切放大 OCR 一次，並接受常見的 OCR 誤字（經成／理成）。
    """
    parts = []
    for box, text, score in (res or []):
        if score < MIN_CONF:
            continue
        cx, _cy = _box_center(box)
        if wd is not None and cx < wd * 0.70:  # 只認右側任務欄，避免聊天／道具說明誤判
            continue
        parts.append(clean(text))
    joined = "".join(parts)
    m = re.search(r"(?:達成|达成|达到|到達|到达|已達|已达|達|达|經成|经成|經成|理成|裡成|経成|成)\s*(\d{1,2})\s*[級级]", joined)
    if m:
        return int(m.group(1))
    if img is None:
        return None
    try:
        h, w = img.shape[:2]
        crop = img[int(h * 0.13):int(h * 0.32), int(w * 0.72):w]
        rgb = np.ascontiguousarray(crop[:, :, ::-1])
        pil = PILImage.fromarray(rgb)
        pil = pil.resize((pil.width * 2, pil.height * 2), PILImage.LANCZOS)
        up = np.array(pil)[:, :, ::-1].copy()
        res2, _ = ocr(up)
        joined2 = ""
        for _box, text, score in (res2 or []):
            if score >= MIN_CONF:
                joined2 += _norm_ui_text(text)
        # 已確認是右側任務欄，這裡只要抓「XX級」；OCR 常把「達成」讀成「經成／理成／完成」
        m2 = re.search(r"(\d{1,2})\s*[級级]", joined2)
        if m2:
            return int(m2.group(1))
    except Exception:
        pass
    return None

def read_player_level(img):
    """讀取左上角頭像旁的等級數字。回傳 int 或 None（讀不到就保留舊值）。"""
    try:
        h, w = img.shape[:2]
        crop = img[:max(1, int(h * 0.14)), :max(1, int(w * 0.16))]
        rgb = np.ascontiguousarray(crop[:, :, ::-1])
        pil = PILImage.fromarray(rgb)
        pil = pil.resize((pil.width * 2, pil.height * 2), PILImage.LANCZOS)
        up = np.array(pil)[:, :, ::-1].copy()
        res, _ = ocr(up)
        best = None
        for box, text, score in (res or []):
            t = clean(text)
            if float(score) >= 0.55 and re.fullmatch(r"\d{1,3}", t):
                v = int(t)
                if 1 <= v <= 120 and (best is None or float(score) > best[0]):
                    best = (float(score), v)
        return best[1] if best else None
    except Exception:
        return None

def find_difficulty_box(res, tier, hg):
    """找畫面上方難度頁籤（一般／困難／非常困難）的中心座標。"""
    for box, text, score in (res or []):
        if score < MIN_CONF:
            continue
        cx, cy = _box_center(box)
        if cy > hg * 0.20:  # 只認最上面的難度頁籤；不要點到地圖上的「1層困難」文字
            continue
        t = _norm_ui_text(text)
        if tier == "困難" and "非常" in t:
            continue
        if any(a in t for a in FARM_DIFFICULTY_ALIASES[tier]):
            return (int(cx), int(cy))
    return None

def parse_dungeon_page(res, player_level, wd, hg):
    """解讀副本關卡頁（例：北方廢墟 1層1區 / Lv.45 建議）。

    回傳 dict：name, floor, recommended, desired, desired_level, click_xy；
    desired 是「目前等級可打的最高難度」，click_xy 是該難度頁籤的位置。
    不是關卡詳情頁、讀不到、或是深層副本就回傳 None（交由原有流程處理）。
    """
    try:
        items = [(box, _norm_ui_text(text), float(score)) for box, text, score in (res or [])
                 if score >= MIN_CONF]
        joined = "".join(t for _b, t, _s in items)
        if "深層" in joined or "深层" in joined:
            return None
        name = None
        for full, short in DUNGEON_ALIASES:
            if full in joined or short in joined:
                name = full
                break
        if name is None:
            return None
        mfloor = re.search(r"([12])\s*[層层]", joined)
        mrec = re.search(r"[Ll][Vv]\s*[.:：]?\s*(\d{1,3})", joined)
        if not mfloor or not mrec:
            return None
        floor = int(mfloor.group(1))
        rec = int(mrec.group(1))
        tiers = DUNGEON_LEVELS.get((name, floor))
        if not tiers:
            return None
        desired = None
        for tier in FARM_TIERS:  # 非常困難 → 困難 → 一般
            if int(player_level) >= tiers[tier]:
                desired = tier
                break
        if desired is None:
            return {"name": name, "floor": floor, "recommended": rec,
                    "desired": None, "desired_level": None, "click_xy": None}
        desired_level = tiers[desired]
        click_xy = None
        if rec != desired_level:
            click_xy = find_difficulty_box(res, desired, hg)
        return {"name": name, "floor": floor, "recommended": rec,
                "desired": desired, "desired_level": desired_level, "click_xy": click_xy}
    except Exception:
        return None

def best_farm_target(player_level):
    """依 DUNGEON_LEVELS 找出目前等級下「建議等級最高」的可進入普通副本。

    回傳 (best_level, [(副本名, 樓層, 難度), ...])；找不到回 (0, [])。
    這是給半自動刷本的安全鎖：避免把 Lv.22 的難度當成 Lv.32 的練級本。
    """
    best_level = 0
    best = []
    try:
        for (name, floor), tiers in DUNGEON_LEVELS.items():
            for tier, lv in tiers.items():
                if lv <= int(player_level):
                    if lv > best_level:
                        best_level = lv
                        best = [(name, floor, tier)]
                    elif lv == best_level:
                        best.append((name, floor, tier))
    except Exception:
        return (0, [])
    return (best_level, best)

def find_entry_cost(res, wd, hg):
    """從右下角「10 進入」讀出進場費用。讀不到回 None。"""
    items = []
    for box, text, score in (res or []):
        if score < MIN_CONF:
            continue
        cx, cy = _box_center(box)
        if cx < wd * 0.58 or cy < hg * 0.83:
            continue
        items.append((cx, cy, clean(text)))
    for cx, cy, t in items:
        if not ("進入" in t or "进入" in t):
            continue
        m = re.search(r"(\d{1,3})[進进]入", t)
        if m:  # OCR 把「10 進入」合在同一個框
            return int(m.group(1))
        # OCR 把費用和「進入」分成兩個框：找同一列、左邊最近的純數字
        near = [(x, int(s)) for x, y, s in items
                if s.isdigit() and abs(y - cy) < hg * 0.04 and 0 < cx - x < wd * 0.15]
        if near:
            return max(near)[1]
    return None

def read_page_silver(img):
    """讀副本頁右上角的銀幣數量（金幣右邊那個小數字）。讀不到回 None。"""
    try:
        h, w = img.shape[:2]
        crop = img[:max(1, int(h * 0.12)), int(w * 0.70):]
        rgb = np.ascontiguousarray(crop[:, :, ::-1])
        pil = PILImage.fromarray(rgb)
        pil = pil.resize((pil.width * 3, pil.height * 3), PILImage.LANCZOS)
        up = np.array(pil)[:, :, ::-1].copy()
        res, _ = ocr(up)
        nums = []
        for box, text, score in (res or []):
            t = clean(text)
            if float(score) >= 0.55 and t.isdigit():
                cx, _cy = _box_center(box)
                v = int(t)
                if 0 <= v <= 999:
                    nums.append((cx, v))
        if nums:
            return max(nums)[1]  # 最右邊的才是銀幣（左邊是金幣）
    except Exception:
        pass
    return None

# ===================== 交付（傳達）與刻印強化引導 =====================
ENHANCE_GREEN_ZONE = (0.60, 1.00, 0.86, 0.99)
ENHANCE_GREEN_MIN = 800

def _norm_ui_text(text):
    """OCR 文字正規化（給對話/按鈕比對用；保留 / 和數字）。"""
    t = re.sub(r"\s+", "", str(text))
    for a, b in (("传", "傳"), ("伝", "傳"), ("赛", "賽"), ("达", "達"), ("确", "確"), ("认", "認"),
                 ("强", "強"), ("无", "無"), ("会", "會"), ("将", "將"),
                 ("装", "裝"), ("备", "備"), ("与", "與"), ("击", "擊"),
                 ("动", "動"), ("画", "畫"), ("级", "級"), ("难", "難"),
                 ("确", "確"), ("＋", "+"), ("赢", "贏")):
        t = t.replace(a, b)
    return t

def plan_delivery(res, wd, hg):
    """判斷目前是不是「傳達」（交付道具）畫面，以及下一步該點哪裡。

    回傳 {"action": ..., "xy": ...}；不是傳達畫面回 None。
    action:
      confirm  = 「將交付裝備…仍要交付嗎？」確認彈窗 → 點「確認」
      deliver  = 道具已放入、綠色「傳達」可按 → 點「傳達」
      pick     = 數量還不足 → 點右側清單最上面的可交付道具
      equipped = 「配戴中的道具無法交付」→ 需要玩家先解除配戴
      wait     = 畫面讀取中
    """
    try:
        rows = []
        for box, text, score in (res or []):
            if score < MIN_CONF:
                continue
            cx, cy = _box_center(box)
            rows.append((cx, cy, _norm_ui_text(text)))
        has_title = any("傳達" in t and cy < hg * 0.15 and cx < wd * 0.30
                        for cx, cy, t in rows)
        if not has_title:
            return None
        joined = "".join(t for _cx, _cy, t in rows)

        # 1) 符文會消失的確認彈窗優先於底下的傳達畫面
        if ("仍要交付" in joined or "符文也會一併消失" in joined
                or "符文也会一并消失" in joined):
            for cx, cy, t in rows:
                if cy > hg * 0.78 and t.startswith("確"):
                    return {"action": "confirm", "xy": (int(cx), int(cy))}
            return {"action": "wait"}

        # 2) 要交付的裝備穿在身上
        if "配戴中的道具無法交付" in joined or "配戴中的道具无法交付" in joined:
            return {"action": "equipped"}

        # 3) 綠色傳達按鈕（在標題「傳達」下方、畫面左半）
        button = None
        for cx, cy, t in rows:
            if "傳達" in t and cy > hg * 0.30 and cx < wd * 0.60:
                button = (int(cx), int(cy))
                break
        if button is None:
            return {"action": "wait"}

        # 4) 中央數量 x/y；有任一項 x < y 就表示還要從右側清單選道具
        fracs = re.findall(r"(\d{1,2})/(\d{1,2})", joined)
        need_more = any(int(a) < int(b) for a, b in fracs)
        if need_more:
            cands = [(cy, cx) for cx, cy, t in rows
                     if cx > wd * 0.60 and hg * 0.14 < cy < hg * 0.55 and t
                     and not any(skip in t for skip in ("長按", "道具可", "詳細", "详细"))]
            if cands:
                cy, cx = min(cands)
                return {"action": "pick", "xy": (int(cx), int(cy))}
            return {"action": "pick", "xy": (int(wd * 0.67), int(hg * 0.17))}
        return {"action": "deliver", "xy": button}
    except Exception:
        return None

def find_enhance_button(res, img, wd, hg):
    """找「刻印強化」畫面的綠色「強化+1」按鈕中心；不是這個畫面回 None。"""
    try:
        header = False
        for box, text, score in (res or []):
            if score < MIN_CONF:
                continue
            cx, cy = _box_center(box)
            t = _norm_ui_text(text)
            # OCR 有時會在進出副本的過場把左上角其他文字讀成「強化+1」；
            # 真正按鈕固定在右下綠色區，必須同時符合位置才接受 OCR 命中。
            if "強化+1" in t and cx > wd * 0.60 and cy > hg * 0.85:
                return (int(cx), int(cy))
            if cy < hg * 0.13 and "刻印強化" in t and len(t) <= 8:
                header = True
        if header:
            blob = _color_blob(img, wd, hg, ENHANCE_GREEN_ZONE,
                               lambda r, g, b: (g > 120) & ((g - r) > 40) & ((g - b) > 30),
                               ENHANCE_GREEN_MIN)
            if blob:
                return (int(blob[0]), int(blob[1]))
    except Exception:
        pass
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
        if BACKGROUND_INPUT:
            if not getattr(win, "_hWnd", None):
                print("⚠ 借用游標模式找不到遊戲視窗代碼（hwnd）；請把 BACKGROUND_INPUT 改回 False 使用前景模式。")
                return
        else:
            try: win.activate()
            except Exception: pass
        time.sleep(0.5)
    else:
        print("⚠ 找不到標題含「%s」的視窗" % WINDOW_TITLE)
        return

    rel = load_or_calibrate(win)

    if BACKGROUND_INPUT:
        print("短暫借用游標模式：每次點擊只會把游標瞬移到目標約 0.2 秒，點完立刻移回原位。")
        print("其餘時間滑鼠完全自由，也不會把遊戲切到前景。")
        print("請讓遊戲視窗留在螢幕畫面上、不要被其他視窗遮住（被遮住時 OCR 會讀到別的視窗）。")
        print("停止：按 Ctrl+C（可先點一下這個黑色視窗）。")
        print("3 秒後開始…")
    else:
        print("3 秒後開始，請切回遊戲視窗…")
    for i in (3, 2, 1):
        print(i); time.sleep(1)
    if not BACKGROUND_INPUT:
        try: win.activate()
        except Exception: pass
        time.sleep(0.3)
        print("開始！停止：Ctrl+C，或滑鼠甩到左上角")
    else:
        print("開始！不搶前景模式停止：Ctrl+C")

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
    farm_armed = False
    farm_disabled = False
    farm_target_level = 0
    farm_level = None
    farm_runs = 0
    farm_check_cd = 0.0
    farm_level_cd = 0.0
    farm_status_cd = 0.0
    farm_wait_cd = 0.0
    farm_diff_cd = 0.0
    farm_diff_tier = None
    farm_diff_tries = 0
    delivery_cd = 0.0
    delivery_warn_cd = 0.0
    delivery_pause_until = 0.0
    enhance_cd = 0.0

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

            # 0) 卡等自動刷副本：偵測右側任務「達成XX級」＋左上角等級
            now = time.time()
            if AUTO_FARM and not farm_disabled:
                if not farm_armed and now >= farm_check_cd:
                    farm_check_cd = now + 1.5
                    target_level = find_level_gate(res, wd, img)
                    if target_level:
                        lvl = read_player_level(img)
                        if lvl is not None and lvl < target_level:
                            farm_armed = True
                            farm_target_level = target_level
                            farm_level = lvl
                            farm_runs = 0
                            farm_level_cd = now + FARM_LEVEL_CHECK_EVERY
                            farm_status_cd = now + FARM_STATUS_EVERY
                            farm_wait_cd = 0.0
                            farm_diff_tier = None
                            farm_diff_tries = 0
                            print("★ 卡等了！主線要求 Lv.%d，目前 Lv.%d → 進入卡等刷副本模式" % (target_level, lvl))
                            print("  請手動在遊戲中打開要刷的副本關卡頁（有 Lv.xx 建議與「進入」按鈕）。")
                            print("  之後我會自動選最高可打難度、進本、打完再進；升到 Lv.%d 就停。" % target_level)
                if farm_armed and now >= farm_level_cd:
                    farm_level_cd = now + FARM_LEVEL_CHECK_EVERY
                    lvl = read_player_level(img)
                    if lvl is not None:
                        farm_level = lvl
                        if lvl >= farm_target_level:
                            print("★ 已達 Lv.%d（目標 Lv.%d）→ 結束本次卡等刷副本。共自動進場 %d 次。"
                                  % (lvl, farm_target_level, farm_runs))
                            print("  請按 Ctrl+C 後重新啟動 run.bat，讓一般主線流程繼續（刷本模式本次啟動已停用）。")
                            farm_armed = False
                            farm_disabled = True
                            farm_diff_tier = None
                            farm_diff_tries = 0
                            farm_check_cd = now + 2.0
                        elif now >= farm_status_cd:
                            farm_status_cd = now + FARM_STATUS_EVERY
                            print("  [卡等刷本] 目前 Lv.%d → 目標 Lv.%d，已進 %d 場"
                                  % (lvl, farm_target_level, farm_runs))

            if AUTO_FARM and farm_disabled and has_any(res, PURPLE_TRIGGERS):
                # 已停止刷本（達標／銀幣不足／場次上限）：別讓舊的紫色按鈕或通用「進入」文字
                # 又把角色送進副本。請重新啟動 run.bat 繼續一般主線流程。
                if find_purple(img, wd, hg) or has_any(res, ["進入", "进入"]):
                    time.sleep(POLL + random.uniform(0, 0.12))
                    continue

            # 0.6) 交付類型任務（任何會開「傳達」畫面的任務都通用）
            plan = plan_delivery(res, wd, hg)
            if plan is None and time.time() < delivery_pause_until:
                # 已提示玩家手動解除配戴：暫停其他自動點擊，等你處理完回到傳達畫面
                time.sleep(POLL + random.uniform(0, 0.12))
                continue
            if plan:
                delivery_pause_until = 0.0
                action = plan.get("action")
                if action == "equipped":
                    if now >= delivery_warn_cd:
                        delivery_warn_cd = now + 10.0
                        print("⚠ 要交付的裝備目前穿在身上（配戴中的道具無法交付）。")
                        print("  → 請到背包把該裝備「解除配戴」再重新打開傳達畫面；這 2 分鐘內我會先暫停其他點擊，之後自動繼續。")
                    delivery_pause_until = now + 120.0
                    time.sleep(POLL + random.uniform(0, 0.12))
                    continue
                if action == "wait":
                    time.sleep(POLL + random.uniform(0, 0.12))
                    continue
                if time.time() < delivery_cd:
                    time.sleep(POLL + random.uniform(0, 0.12))
                    continue
                tx, ty = plan["xy"]
                sx, sy = jit(x + tx), jit(y + ty)
                if action == "confirm":
                    print("→ 交付確認：點「確認」（接受符文消失）@(%d,%d)" % (sx, sy))
                elif action == "deliver":
                    print("→ 傳達：點「傳達」@(%d,%d)" % (sx, sy))
                else:
                    print("→ 傳達：點選右側要交付的道具 @(%d,%d)" % (sx, sy))
                click_at(win, sx, sy)
                last_action = time.time()
                delivery_cd = time.time() + 1.5
                pause(AFTER_CLICK)
                continue

            # 0.7) 刻印強化引導：只按右下角綠色「強化+1」，其餘動畫交給遊戲
            enhance_xy = find_enhance_button(res, img, wd, hg)
            if enhance_xy:
                if time.time() >= enhance_cd:
                    ex, ey = jit(x + enhance_xy[0]), jit(y + enhance_xy[1])
                    print("→ 刻印強化：點綠色「強化+1」@(%d,%d)" % (ex, ey))
                    click_at(win, ex, ey)
                    last_action = time.time()
                    enhance_cd = time.time() + 4.0
                    pause(AFTER_CLICK)
                    continue
                time.sleep(POLL + random.uniform(0, 0.12))
                continue

            # 1) 畫面規則
            sr = match_screen_rule(res)
            if sr:
                rx, ry, trig = sr
                px, py = jit(x + wd * rx), jit(y + hg * ry)
                print("→ 畫面「%s」→ 點底部按鈕 @(%d,%d)" % (trig, px, py))
                click_at(win, px, py)
                last_action = time.time()
                pause(AFTER_CLICK)
                continue

            # 2) 升級獎勵畫面
            if time.time() >= reward_cd:
                is_reward = has_any(res, REWARD_TRIGGERS) or (
                    not moving and not has_any(res, REWARD_EXCLUDE_TRIGGERS)
                    and is_reward_screen(img, wd, hg))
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
                    click_at(win, px, py)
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
                    click_at(win, px, py)
                    reward_pending_until = 0.0
                    last_action = time.time()
                    reward_cd = time.time() + 1.2
                    pause(AFTER_CLICK)
                    continue

            # 3) 紫色按鈕（只在有「地下城/廢墟」時才啟用）
            if time.time() >= purple_cd and has_any(res, PURPLE_TRIGGERS):
                pu = find_purple(img, wd, hg)
                if pu:
                    now = time.time()
                    allow_enter = True
                    if AUTO_FARM and farm_armed:
                        plan = parse_dungeon_page(res, farm_level or 0, wd, hg)
                        if plan is None:
                            allow_enter = False
                            if now >= farm_wait_cd:
                                farm_wait_cd = now + 8.0
                                print("  [卡等刷本] 這一頁沒有 Lv.xx 建議（可能是地圖／副本總覽）→ 為了避免進錯難度，先不進入。")
                                print("  → 請手動選好副本與樓層，開到有「Lv.xx 建議」與「進入」按鈕的關卡詳情頁。")
                        else:
                            if plan["desired"] is None:
                                allow_enter = False
                                if now >= farm_wait_cd:
                                    farm_wait_cd = now + 6.0
                                    print("  [卡等刷本] 這個副本最低建議 Lv.%d，目前 Lv.%s，先不進入；請打開較低等的副本頁。"
                                          % (plan["recommended"], farm_level))
                            elif plan["recommended"] != plan["desired_level"]:
                                if plan["desired"] != farm_diff_tier:
                                    farm_diff_tier = plan["desired"]
                                    farm_diff_tries = 0
                                click_xy = plan.get("click_xy")
                                if farm_diff_tries < 2 and click_xy and now >= farm_diff_cd:
                                    dx = jit(x + click_xy[0]); dy = jit(y + click_xy[1])
                                    print("→ 卡等刷本：切換難度到「%s」（建議 Lv.%d）@(%d,%d)"
                                          % (plan["desired"], plan["desired_level"], dx, dy))
                                    click_at(win, dx, dy)
                                    last_action = time.time()
                                    farm_diff_tries += 1
                                    farm_diff_cd = time.time() + FARM_DIFF_COOLDOWN
                                    pause(AFTER_CLICK)
                                    continue
                                elif plan["recommended"] > farm_level:
                                    allow_enter = False
                                    if now >= farm_wait_cd:
                                        farm_wait_cd = now + 6.0
                                        print("  [卡等刷本] 想切換到「%s」但畫面仍是 Lv.%d（高於目前 Lv.%d）；先停在這裡，請確認該難度是否已解鎖。"
                                              % (plan["desired"], plan["recommended"], farm_level))
                                elif now >= farm_wait_cd:
                                    farm_wait_cd = now + 6.0
                                    print("  [卡等刷本] 無法切到「%s」，先用畫面目前的 Lv.%d 難度進入。"
                                          % (plan["desired"], plan["recommended"]))
                            elif FARM_REQUIRE_HIGHEST:
                                best_level, best_targets = best_farm_target(farm_level or 0)
                                if best_level and plan["recommended"] < best_level:
                                    allow_enter = False
                                    if now >= farm_wait_cd:
                                        farm_wait_cd = now + 8.0
                                        target_text = "、".join(
                                            "%s %d層 %s" % (nm, fl, tr) for nm, fl, tr in best_targets)
                                        print("  [卡等刷本] 目前開的是 %s %d層「%s」建議 Lv.%d；"
                                              % (plan["name"], plan["floor"], plan["desired"], plan["recommended"]))
                                        print("  → 以 Lv.%s 計，建議等級最高的可進入副本是：%s（建議 Lv.%d）。先不進入。"
                                              % (farm_level, target_text, best_level))
                                        print("  → 請改開上面那個副本／樓層的關卡詳情頁（有 Lv.xx 建議）。")
                                else:
                                    farm_diff_tries = 0
                            else:
                                farm_diff_tries = 0
                    if allow_enter and AUTO_FARM and farm_armed:
                        cost = find_entry_cost(res, wd, hg)
                        if cost is None:
                            cost = FARM_DEFAULT_COST
                        silver = read_page_silver(img)
                        if silver is not None and silver < cost:
                            print("⚠ 卡等刷本：銀幣只剩 %d，不夠進場 %d → 停止自動刷本，請補銀幣後重跑。"
                                  % (silver, cost))
                            farm_armed = False
                            farm_disabled = True
                            allow_enter = False
                        elif FARM_MAX_RUNS and farm_runs >= FARM_MAX_RUNS:
                            print("⚠ 卡等刷本：已達本次上限 %d 場 → 停止自動刷本，請視需要調高 FARM_MAX_RUNS。"
                                  % FARM_MAX_RUNS)
                            farm_armed = False
                            farm_disabled = True
                            allow_enter = False
                        else:
                            farm_runs += 1
                            print("★ 卡等刷本：第 %d 場（Lv.%s → 目標 Lv.%d，費用 %d 銀幣%s）"
                                  % (farm_runs, farm_level, farm_target_level, cost,
                                     "，剩餘 %d" % silver if silver is not None else ""))
                            farm_diff_tier = None
                            farm_diff_tries = 0
                    if allow_enter:
                        px, py = jit(pu[0] + x), jit(pu[1] + y)
                        print("→ 紫色按鈕 @(%d,%d) 像素=%d" % (px, py, pu[2]))
                        click_at(win, px, py)
                        last_action = time.time()
                        purple_cd = time.time() + 1.6
                        pause(AFTER_CLICK)
                        continue
                    elif not allow_enter:
                        time.sleep(POLL + random.uniform(0, 0.12))
                        continue

            # 4) 道具詳情 → 綠色「使用」
            if time.time() >= green_cd and has_any(res, GREEN_TRIGGERS):
                gr = find_green(img, wd, hg)
                if gr:
                    px, py = jit(gr[0] + x), jit(gr[1] + y)
                    print("→ 道具「使用」綠色按鈕 @(%d,%d) 像素=%d" % (px, py, gr[2]))
                    click_at(win, px, py)
                    last_action = time.time()
                    green_cd = time.time() + 1.6
                    pause(AFTER_CLICK)
                    continue
                sw = find_short_word(res, ["使用"])
                if sw:
                    px, py = jit(sw[0] + x), jit(sw[1] + y)
                    print("→ 道具「使用」文字按鈕 @(%d,%d)" % (px, py))
                    click_at(win, px, py)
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
                    click_at(win, px, py)
                    last_action = time.time()
                    dialog_cd = time.time() + DIALOG_COOLDOWN
                    pause(AFTER_CLICK)
                    continue
                db = find_word_center(res, ["介紹", "介绍"])
                if db:
                    px, py = jit(db[0] + x), jit(db[1] + y)
                    print("→ 對話選項（文字）[%s] @(%d,%d)" % (db[2], px, py))
                    click_at(win, px, py)
                    last_action = time.time()
                    dialog_cd = time.time() + DIALOG_COOLDOWN
                    pause(AFTER_CLICK)
                    continue
                eb = find_word_center(res, DIALOG_TRIGGERS)
                if eb:
                    px, py = jit(eb[0] + x), jit(eb[1] + y)
                    print("→ 沒有任務選項，點「結束對話」@(%d,%d)" % (px, py))
                    click_at(win, px, py)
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
                    click_at(win, px, py)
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
                click_at(win, px, py)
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
                if AUTO_FARM and farm_armed:
                    # 刷本模式中不要點「任務追蹤」；等使用者開副本頁或等戰鬥畫面切換
                    time.sleep(POLL + random.uniform(0, 0.12))
                    continue
                if (not moving) and idle >= IDLE_BEFORE_FALLBACK:
                    px = jit(x + wd * rel[0])
                    py = jit(y + hg * rel[1])
                    print("→ 畫面靜止 %.0f 秒，點任務追蹤 @(%d,%d)" % (idle, px, py))
                    click_at(win, px, py)
                    last_action = time.time()
                    pause(FALLBACK_WAIT)
                else:
                    time.sleep(POLL + random.uniform(0, 0.12))
                continue

            _, s, box, text, odx, ody = best
            cx = jit(int(sum(p[0] for p in box) / 4) + x + odx)
            cy = jit(int(sum(p[1] for p in box) / 4) + y + ody)
            print("→ 點擊 [%s] @(%d,%d) score=%.2f" % (text, cx, cy, s))
            click_at(win, cx, cy)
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
