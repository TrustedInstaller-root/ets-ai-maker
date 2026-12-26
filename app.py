# -*- coding: utf-8 -*-
"""E听说助手 - 单文件启动器（Python + tkinter，自定义无边框现代化界面）"""
import os, sys, shutil, subprocess, time, threading, traceback, re, ctypes
from datetime import datetime

APP_NAME = "E听说助手"
APP_USER_MODEL_ID = "ETingshuo.Assistant.SingleFile"
IS_FROZEN = getattr(sys, "frozen", False)
if IS_FROZEN:
    APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))
MUSIC_DIR = os.path.join(APP_DIR, "music")
LOG_DIR = os.path.join(APP_DIR, "log")
MAIN_LOG = os.path.join(LOG_DIR, "main.log")
ERROR_LOG = os.path.join(LOG_DIR, "error.log")
CREATE_NO_WINDOW = 0x08000000

def resource_root():
    if IS_FROZEN:
        return os.path.join(getattr(sys, "_MEIPASS"), "embed")
    return os.environ.get("ESHITU_EMBED_DIR", os.path.join(APP_DIR, "embed"))

def now():
    return datetime.now().strftime("%H:%M:%S")

def file_log(line, path=MAIN_LOG):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass

startup_logs = []
def startup(msg, level="INFO"):
    line = f"[{now()}] [{level}] {msg}"
    startup_logs.append(line)
    file_log(line)

def sync_embedded(logger):
    src_root = resource_root()
    if not os.path.isdir(src_root):
        logger(f"未找到内置资源目录：{src_root}", "WARN")
        return
    for sub in ("scripts", "tools", "modules", "assets", "runtime"):
        src_sub = os.path.join(src_root, sub)
        dst_sub = os.path.join(APP_DIR, sub)
        if not os.path.isdir(src_sub):
            continue
        for root, dirs, files in os.walk(src_sub):
            rel = os.path.relpath(root, src_sub)
            dst_dir = dst_sub if rel == "." else os.path.join(dst_sub, rel)
            os.makedirs(dst_dir, exist_ok=True)
            for fn in files:
                s = os.path.join(root, fn)
                d = os.path.join(dst_dir, fn)
                try:
                    if (not os.path.exists(d)) or os.path.getsize(d) != os.path.getsize(s):
                        shutil.copy2(s, d)
                except Exception as e:
                    logger(f"释放文件失败 {fn}: {e}", "ERROR")

def ensure_environment(logger):
    # 首次运行/缺失时在同目录生成所需文件夹
    for d in (MUSIC_DIR, LOG_DIR):
        if not os.path.isdir(d):
            os.makedirs(d, exist_ok=True)
            logger(f"已创建文件夹：{d}")
    sync_embedded(logger)
    for sub in ("runtime", "tools", "scripts", "modules", "assets"):
        d = os.path.join(APP_DIR, sub)
        if not os.path.isdir(d):
            logger(f"缺少文件夹：{d}", "WARN")
    # 当前套题预置音频种子
    seed = os.path.join(APP_DIR, "assets", "tts_seed", "684592")
    target = os.path.join(MUSIC_DIR, "684592")
    try:
        if os.path.isdir(seed):
            os.makedirs(target, exist_ok=True)
            if not [x for x in os.listdir(target) if x.lower().endswith(".wav")]:
                for fn in os.listdir(seed):
                    if fn.lower().endswith(".wav"):
                        shutil.copy2(os.path.join(seed, fn), os.path.join(target, fn))
                logger("已将当前套题标准答案音频复制到 music\\684592")
    except Exception as e:
        logger(f"复制音频种子失败：{e}", "ERROR")

def resolve_node(logger):
    bundled = os.path.join(APP_DIR, "runtime", "node.exe")
    if os.path.isfile(bundled):
        return bundled, "内置 Node 运行时"
    sysnode = shutil.which("node.exe") or shutil.which("node")
    if sysnode:
        return sysnode, "系统已安装 Node"
    inst = os.path.join(APP_DIR, "tools", "install_node.ps1")
    if os.path.isfile(inst):
        logger("未检测到 Node.js，正在自动下载安装...", "WARN")
        try:
            subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", inst],
                           creationflags=CREATE_NO_WINDOW, timeout=360)
        except Exception as e:
            logger(f"自动安装 Node 失败：{e}", "ERROR")
        if os.path.isfile(bundled):
            return bundled, "自动下载安装的 Node"
    return None, "未检测到 Node.js"

def ets_running():
    # 优先用进程快照直接判断，避免每次 tasklist 带来约 1 秒启动等待。
    if os.name == "nt":
        try:
            from ctypes import wintypes

            class PROCESSENTRY32W(ctypes.Structure):
                _fields_ = [
                    ("dwSize", wintypes.DWORD),
                    ("cntUsage", wintypes.DWORD),
                    ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t),
                    ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", wintypes.LONG),
                    ("dwFlags", wintypes.DWORD),
                    ("szExeFile", wintypes.WCHAR * 260),
                ]

            kernel32 = ctypes.windll.kernel32
            kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
            kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
            kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
            kernel32.Process32FirstW.restype = wintypes.BOOL
            kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
            kernel32.Process32NextW.restype = wintypes.BOOL
            kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
            kernel32.CloseHandle.restype = wintypes.BOOL

            snapshot = kernel32.CreateToolhelp32Snapshot(0x00000002, 0)  # TH32CS_SNAPPROCESS
            invalid_handle = ctypes.c_void_p(-1).value
            if snapshot and snapshot != invalid_handle:
                try:
                    entry = PROCESSENTRY32W()
                    entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
                    ok = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
                    while ok:
                        if entry.szExeFile.lower() == "etsshell.exe":
                            return True
                        ok = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
                finally:
                    kernel32.CloseHandle(snapshot)
                return False
        except Exception:
            pass
    try:
        r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq ETSShell.exe", "/NH"],
                           capture_output=True, timeout=8, creationflags=CREATE_NO_WINDOW)
        out = (r.stdout or b"").decode("mbcs", errors="ignore").lower()
        return "etsshell.exe" in out
    except Exception:
        return False

def write_ini_if_needed():
    pass


# ---------------------------------------------------------------------------
# Windows 无边框窗口支持：DPI、任务栏按钮、DWM 圆角与深色边框
# ---------------------------------------------------------------------------

def enable_modern_windows():
    """在创建 Tk 窗口前调用：启用 DPI 感知并设置独立的 AppUserModelID。"""
    if os.name != "nt":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except Exception:
        pass

def get_work_area(root=None):
    """返回可用桌面区域（排除任务栏），单位：物理像素。"""
    if os.name == "nt":
        try:
            from ctypes import wintypes
            rect = wintypes.RECT()
            if ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(rect), 0):
                if rect.right > rect.left and rect.bottom > rect.top:
                    return rect.left, rect.top, rect.right, rect.bottom
        except Exception:
            pass
    if root is not None:
        try:
            return 0, 0, root.winfo_screenwidth(), root.winfo_screenheight()
        except Exception:
            pass
    return 0, 0, 1366, 768

def toplevel_hwnd(root):
    if os.name != "nt":
        return 0
    try:
        frame = root.wm_frame()
        if frame:
            try:
                return int(frame, 0)
            except Exception:
                return int(frame, 16)
    except Exception:
        pass
    try:
        child = root.winfo_id()
        parent = ctypes.windll.user32.GetParent(child)
        return parent or child
    except Exception:
        return 0

def show_window(hwnd, command):
    if os.name != "nt" or not hwnd:
        return
    try:
        from ctypes import wintypes
        fn = ctypes.windll.user32.ShowWindow
        fn.argtypes = [wintypes.HWND, ctypes.c_int]
        fn.restype = wintypes.BOOL
        fn(hwnd, command)
    except Exception:
        pass

def apply_borderless_window(root):
    """去掉系统标题栏后，让无边框窗口仍显示任务栏按钮并拥有 Win11 圆角。"""
    if os.name != "nt":
        return 0
    hwnd = toplevel_hwnd(root)
    if not hwnd:
        return 0
    try:
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        get_long = user32.GetWindowLongPtrW
        set_long = user32.SetWindowLongPtrW
        get_long.argtypes = [wintypes.HWND, ctypes.c_int]
        get_long.restype = ctypes.c_ssize_t
        set_long.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
        set_long.restype = ctypes.c_ssize_t
        GWL_EXSTYLE = -20
        WS_EX_APPWINDOW = 0x00040000
        WS_EX_TOOLWINDOW = 0x00000080
        ex = get_long(hwnd, GWL_EXSTYLE)
        ex = (ex | WS_EX_APPWINDOW) & ~WS_EX_TOOLWINDOW
        set_long(hwnd, GWL_EXSTYLE, ex)
        user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                        ctypes.c_int, ctypes.c_int, ctypes.c_uint]
        user32.SetWindowPos.restype = wintypes.BOOL
        # SWP_NOSIZE | SWP_NOMOVE | SWP_NOZORDER | SWP_FRAMECHANGED | SWP_NOACTIVATE
        user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0020 | 0x0010)
        try:
            dwm = ctypes.windll.dwmapi
            dwm.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
            dwm.DwmSetWindowAttribute.restype = ctypes.c_long
            # DWMWA_WINDOW_CORNER_PREFERENCE = 33, DWMWCP_ROUND = 2
            corner = ctypes.c_int(2)
            dwm.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(corner), ctypes.sizeof(corner))
            # DWMWA_USE_IMMERSIVE_DARK_MODE = 20
            dark = ctypes.c_int(1)
            dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark), ctypes.sizeof(dark))
            # DWMWA_BORDER_COLOR = 34（COLORREF 0x00BBGGRR，深蓝灰细边）
            border_color = ctypes.c_uint(0x00301C10)
            dwm.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(border_color), ctypes.sizeof(border_color))
        except Exception:
            pass
    except Exception:
        pass
    return hwnd

def minimize_borderless_window(root):
    if os.name == "nt":
        hwnd = toplevel_hwnd(root)
        if hwnd:
            show_window(hwnd, 6)  # SW_MINIMIZE
            return
    try:
        root.iconify()
    except Exception:
        pass


def run_gui():
    enable_modern_windows()
    import tkinter as tk
    import tkinter.font as tkfont
    from tkinter import messagebox
    from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageTk

    UI_FONT_CANDIDATES = ("Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", "Arial")
    MONO_FONT_CANDIDATES = ("Cascadia Mono", "Cascadia Code", "Consolas", "Courier New")
    WIN_FONT_DIR = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")

    def rgba(value, alpha=255):
        value = value.lstrip("#")
        return (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16), alpha)

    def pick_family(candidates, fallback="Arial"):
        try:
            available = set(tkfont.families())
        except Exception:
            available = set()
        for name in candidates:
            if name in available:
                return name
        return fallback

    root = tk.Tk()
    root.withdraw()
    root.title(APP_NAME)
    root.configure(bg="#09111e")
    root.overrideredirect(True)
    try:
        root.resizable(False, False)
    except Exception:
        pass

    ico_candidates = [
        os.path.join(APP_DIR, "assets", "app.ico"),
        os.path.join(resource_root(), "assets", "app.ico"),
    ]
    ico_path = next((p for p in ico_candidates if os.path.isfile(p)), None)
    if ico_path:
        try:
            root.iconbitmap(default=ico_path)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # DPI 缩放与窗口尺寸：以 960 × 700 为设计稿，按系统 DPI 等比缩放
    # ------------------------------------------------------------------
    try:
        dpi_scale = root.winfo_fpixels("1i") / 96.0
    except Exception:
        dpi_scale = 1.0
    dpi_scale = max(0.8, min(2.0, dpi_scale))
    wa = get_work_area(root)
    avail_w = max(640, wa[2] - wa[0])
    avail_h = max(480, wa[3] - wa[1])
    scale = min(dpi_scale, (avail_w - 32) / 960.0, (avail_h - 32) / 700.0)
    scale = max(0.72, min(1.8, round(scale * 20) / 20.0))
    fit_scale = min((avail_w - 16) / 960.0, (avail_h - 16) / 700.0)
    if scale > fit_scale:
        scale = max(0.72, fit_scale)

    W = max(1, int(round(960 * scale)))
    H = max(1, int(round(700 * scale)))
    WIN_X = wa[0] + max(0, (avail_w - W) // 2)
    WIN_Y = wa[1] + max(0, (avail_h - H) // 2)
    root.geometry("%dx%d+%d+%d" % (W, H, WIN_X, WIN_Y))

    def S(value):
        return max(1, int(round(value * scale)))

    def FP(value):
        return max(1, int(round(value * scale)))

    SS = 2  # 所有圆角/卡片图像使用 2 倍超采样，缩放后边缘更平滑

    def P(value):
        return max(1, int(round(value * scale * SS)))

    family_ui = pick_family(UI_FONT_CANDIDATES)
    family_mono = pick_family(MONO_FONT_CANDIDATES, "Consolas")
    font_cache = {}

    def tk_font(size, bold=False, mono=False):
        key = (size, bold, mono)
        font = font_cache.get(key)
        if font is None:
            font = tkfont.Font(
                root=root,
                family=family_mono if mono else family_ui,
                size=-FP(size),
                weight="bold" if bold else "normal",
            )
            font_cache[key] = font
        return font

    pil_font_cache = {}

    def pil_font(px, bold=False):
        key = (px, bold)
        font = pil_font_cache.get(key)
        if font is not None:
            return font
        if bold:
            names = ("msyhbd.ttc", "msyh.ttc", "segoeuib.ttf", "segoeui.ttf", "arialbd.ttf", "arial.ttf")
        else:
            names = ("msyh.ttc", "msyhbd.ttc", "segoeui.ttf", "segoeuib.ttf", "arial.ttf", "arialbd.ttf")
        for name in names:
            path = os.path.join(WIN_FONT_DIR, name)
            if os.path.isfile(path):
                try:
                    font = ImageFont.truetype(path, max(1, int(px)))
                    pil_font_cache[key] = font
                    return font
                except Exception:
                    continue
        font = ImageFont.load_default()
        pil_font_cache[key] = font
        return font

    photo_refs = []

    def make_photo(image, target_w=None, target_h=None):
        if target_w and target_h and image.size != (target_w, target_h):
            image = image.resize((target_w, target_h), Image.Resampling.LANCZOS)
        photo = ImageTk.PhotoImage(image)
        photo_refs.append(photo)
        return photo

    def gradient_image(w, h, stops, horizontal=True):
        """stops = [(0.0, rgba), ..., (1.0, rgba)]"""
        image = Image.new("RGBA", (w, h))
        draw = ImageDraw.Draw(image)

        def sample(t):
            t = max(0.0, min(1.0, t))
            for i in range(len(stops) - 1):
                p0, c0 = stops[i]
                p1, c1 = stops[i + 1]
                if t <= p1 or i == len(stops) - 2:
                    f = 0.0 if p1 == p0 else max(0.0, min(1.0, (t - p0) / (p1 - p0)))
                    return tuple(int(round(c0[k] + (c1[k] - c0[k]) * f)) for k in range(4))
            return stops[-1][1]

        if horizontal:
            for x in range(w):
                draw.line([(x, 0), (x, h)], fill=sample(x / max(1, w - 1)))
        else:
            for y in range(h):
                draw.line([(0, y), (w, y)], fill=sample(y / max(1, h - 1)))
        return image

    def rounded_mask(w2, h2, radius_px):
        mask = Image.new("L", (w2, h2), 0)
        r = max(1, min(int(radius_px), min(w2, h2) // 2))
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, w2 - 1, h2 - 1], radius=r, fill=255)
        return mask

    def rounded_gradient(logical_w, logical_h, radius, stops, horizontal=True):
        w, h = S(logical_w), S(logical_h)
        w2, h2 = w * SS, h * SS
        grad = gradient_image(w2, h2, stops, horizontal=horizontal)
        mask = rounded_mask(w2, h2, P(radius))
        image = Image.new("RGBA", (w2, h2), (0, 0, 0, 0))
        image.paste(grad, (0, 0), mask)
        return image, w, h, w2, h2

    def rounded_panel_photo(logical_w, logical_h, radius, stops, border=None, border_width=1.0, horizontal=True):
        image, w, h, w2, h2 = rounded_gradient(logical_w, logical_h, radius, stops, horizontal=horizontal)
        if border:
            overlay = Image.new("RGBA", (w2, h2), (0, 0, 0, 0))
            ImageDraw.Draw(overlay).rounded_rectangle(
                [0, 0, w2 - 1, h2 - 1], radius=P(radius), outline=border, width=max(1, P(border_width))
            )
            image = Image.alpha_composite(image, overlay)
        return make_photo(image, w, h)

    def gradient_text_photo(text, size_logical, stops):
        px = FP(size_logical) * SS
        font = pil_font(px, bold=True)
        probe = ImageDraw.Draw(Image.new("L", (4, 4), 0))
        bbox = probe.textbbox((0, 0), text, font=font)
        tw = max(1, bbox[2] - bbox[0])
        th = max(1, bbox[3] - bbox[1])
        mask = Image.new("L", (tw, th), 0)
        ImageDraw.Draw(mask).text((-bbox[0], -bbox[1]), text, font=font, fill=255)
        grad = gradient_image(tw, th, stops, horizontal=True)
        image = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
        image.paste(grad, (0, 0), mask)
        return make_photo(image, max(1, int(round(tw / SS))), max(1, int(round(th / SS))))

    def load_logo_photo(logical_px):
        target = S(logical_px)
        for path in ico_candidates:
            if path and os.path.isfile(path):
                try:
                    ico = Image.open(path)
                    try:
                        best = max(ico.ico.sizes(), key=lambda sz: sz[0])
                        image = ico.ico.getimage(best)
                    except Exception:
                        image = ico.copy()
                    image = image.convert("RGBA").resize((target, target), Image.Resampling.LANCZOS)
                    photo = ImageTk.PhotoImage(image)
                    photo_refs.append(photo)
                    return photo
                except Exception:
                    continue
        # 极简兜底图标（正常情况下不会走到这里）
        size = max(2, target * SS)
        image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle([0, 0, size - 1, size - 1], radius=P(5), fill=rgba("#0b2037"))
        draw.rounded_rectangle([P(1.4), P(1.4), size - P(1.4) - 1, size - P(1.4) - 1],
                               radius=P(4), outline=rgba("#63f3e3", 200), width=P(1))
        draw.text((P(4.5), P(5.2)), "E", font=pil_font(FP(10) * SS, bold=True), fill=rgba("#63f3e3"), anchor="lm")
        return make_photo(image, target, target)

    # ------------------------------------------------------------------
    # 图像资源：背景、模式卡片、按钮、环境胶囊等
    # ------------------------------------------------------------------
    def build_background_photo():
        base = gradient_image(
            W, H,
            [(0.0, (14, 25, 45, 255)), (0.55, (10, 19, 34, 255)), (1.0, (7, 13, 25, 255))],
            horizontal=False,
        )
        glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        # 右上蓝色氛围光
        cx, cy, r = int(W * 0.86), S(20), S(320)
        gd.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(42, 112, 255, 64))
        # 左下青色氛围光
        cx, cy, r = S(20), int(H * 0.94), S(300)
        gd.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(30, 205, 184, 36))
        # 中上淡紫点缀
        cx, cy, r = int(W * 0.38), S(112), S(190)
        gd.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(100, 92, 255, 20))
        glow = glow.filter(ImageFilter.GaussianBlur(radius=S(120)))
        base = Image.alpha_composite(base, glow)

        overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        od = ImageDraw.Draw(overlay)
        tb_h = S(42)
        od.rectangle([0, 0, W, tb_h], fill=(17, 30, 52, 188))
        od.line([(S(32), tb_h), (W - S(32), tb_h)], fill=(142, 184, 255, 30), width=max(1, S(1)))
        od.line([(S(32), 0), (W - S(32), 0)], fill=(255, 255, 255, 10), width=max(1, S(1)))
        base = Image.alpha_composite(base, overlay)
        return make_photo(base, W, H)

    MODE_STYLE = {
        "choice": {
            "normal": dict(
                stops=[(0.0, (31, 158, 111, 255)), (1.0, (19, 114, 80, 255))],
                border=(255, 255, 255, 28), deco=(255, 255, 255, 22),
                badge=(255, 255, 255, 30), badge_border=(255, 255, 255, 32),
                icon=(255, 255, 255, 238), title=(255, 255, 255, 255), sub=(231, 247, 243, 255),
            ),
            "hover": dict(
                stops=[(0.0, (38, 176, 128, 255)), (1.0, (24, 131, 94, 255))],
                border=(198, 255, 244, 90), deco=(255, 255, 255, 28),
                badge=(255, 255, 255, 40), badge_border=(255, 255, 255, 50),
                icon=(255, 255, 255, 250), title=(255, 255, 255, 255), sub=(237, 252, 248, 255),
            ),
            "disabled": dict(
                stops=[(0.0, (26, 57, 51, 255)), (1.0, (21, 43, 42, 255))],
                border=(255, 255, 255, 12), deco=(255, 255, 255, 6),
                badge=(255, 255, 255, 10), badge_border=(255, 255, 255, 12),
                icon=(255, 255, 255, 96), title=(183, 201, 197, 255), sub=(130, 153, 149, 255),
            ),
        },
        "mock": {
            "normal": dict(
                stops=[(0.0, (50, 133, 224, 255)), (1.0, (35, 96, 169, 255))],
                border=(255, 255, 255, 28), deco=(255, 255, 255, 22),
                badge=(255, 255, 255, 30), badge_border=(255, 255, 255, 32),
                icon=(255, 255, 255, 238), title=(255, 255, 255, 255), sub=(230, 243, 255, 255),
            ),
            "hover": dict(
                stops=[(0.0, (63, 148, 239, 255)), (1.0, (44, 112, 192, 255))],
                border=(198, 231, 255, 92), deco=(255, 255, 255, 28),
                badge=(255, 255, 255, 40), badge_border=(255, 255, 255, 50),
                icon=(255, 255, 255, 250), title=(255, 255, 255, 255), sub=(236, 247, 255, 255),
            ),
            "disabled": dict(
                stops=[(0.0, (29, 51, 78, 255)), (1.0, (24, 40, 60, 255))],
                border=(255, 255, 255, 12), deco=(255, 255, 255, 6),
                badge=(255, 255, 255, 10), badge_border=(255, 255, 255, 12),
                icon=(255, 255, 255, 96), title=(175, 190, 207, 255), sub=(126, 145, 167, 255),
            ),
        },
    }

    def build_mode_photo(kind, state, logical_w, logical_h):
        style = MODE_STYLE[kind][state]
        w, h = S(logical_w), S(logical_h)
        image, w, h, w2, h2 = rounded_gradient(logical_w, logical_h, 18, style["stops"], horizontal=True)

        # 装饰圆形与描边
        overlay = Image.new("RGBA", (w2, h2), (0, 0, 0, 0))
        od = ImageDraw.Draw(overlay)
        cx, cy, r = P(logical_w - 28), -P(14), P(72)
        od.ellipse([cx - r, cy - r, cx + r, cy + r], fill=style["deco"])
        cx2, cy2, r2 = P(8), P(logical_h + 16), P(46)
        od.ellipse([cx2 - r2, cy2 - r2, cx2 + r2, cy2 + r2], fill=(255, 255, 255, max(2, style["deco"][3] // 3)))
        od.rounded_rectangle([0, 0, w2 - 1, h2 - 1], radius=P(18), outline=style["border"], width=P(1))
        image = Image.alpha_composite(image, overlay)

        # 图标徽章
        badge_layer = Image.new("RGBA", (w2, h2), (0, 0, 0, 0))
        bd = ImageDraw.Draw(badge_layer)
        ix, iy = P(18), P((logical_h - 40) / 2.0)
        size = P(40)
        bd.rounded_rectangle([ix, iy, ix + size, iy + size], radius=P(11),
                             fill=style["badge"], outline=style["badge_border"], width=P(1))
        if kind == "choice":
            points = [(22.5, 9), (11.5, 24.5), (18.7, 24.5), (16.4, 33.5), (28.2, 18.2), (21.2, 18.2)]
            poly = [(ix + P(1 + x), iy + P(1 + y)) for x, y in points]
            bd.polygon(poly, fill=style["icon"])
        else:
            centers = (9.0, 14.5, 20.0, 25.5, 31.0)
            heights = (10.0, 18.0, 26.0, 18.0, 10.0)
            for cx0, bh in zip(centers, heights):
                x0 = ix + P(1 + cx0 - 1.4)
                x1 = ix + P(1 + cx0 + 1.4)
                y0 = iy + P(1 + 20.0 - bh / 2.0)
                y1 = iy + P(1 + 20.0 + bh / 2.0)
                bd.rounded_rectangle([x0, y0, x1, y1], radius=P(1.4), fill=style["icon"])
        image = Image.alpha_composite(image, badge_layer)

        draw = ImageDraw.Draw(image)
        title_font = pil_font(FP(18) * SS, bold=True)
        sub_font = pil_font(FP(12) * SS, bold=False)
        draw.text((P(72), P(41)), "选择题模式" if kind == "choice" else "模考模式",
                  font=title_font, fill=style["title"], anchor="lm")
        draw.text((P(72), P(65)), "单词 PK · 自动答题" if kind == "choice" else "听说模拟套题 · 自动作答",
                  font=sub_font, fill=style["sub"], anchor="lm")
        return make_photo(image, w, h)

    def build_stop_photo(state):
        logical_w, logical_h = 98, 34
        w, h = S(logical_w), S(logical_h)
        w2, h2 = w * SS, h * SS
        if state == "normal":
            fill, border, fg = (255, 133, 133, 38), (255, 133, 133, 78), (255, 198, 198, 255)
        elif state == "hover":
            fill, border, fg = (255, 133, 133, 58), (255, 133, 133, 112), (255, 225, 225, 255)
        else:
            fill, border, fg = (255, 133, 133, 12), (255, 133, 133, 32), (165, 138, 143, 255)
        image = Image.new("RGBA", (w2, h2), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle([0, 0, w2 - 1, h2 - 1], radius=P(10), fill=fill, outline=border, width=P(1))
        sx, sy = P(20), P(14)
        draw.rounded_rectangle([sx, sy, sx + P(6), sy + P(6)], radius=P(1.6), fill=fg)
        draw.text((P(33), P(17.2)), "停止运行", font=pil_font(FP(11.5) * SS, bold=True), fill=fg, anchor="lm")
        return make_photo(image, w, h)

    def build_title_button_photo(kind, hover):
        logical = 28
        w = h = S(logical)
        w2 = h2 = w * SS
        image = Image.new("RGBA", (w2, h2), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        if hover:
            if kind == "close":
                draw.rounded_rectangle([0, 0, w2 - 1, h2 - 1], radius=P(8), fill=(216, 77, 88, 242))
            else:
                draw.rounded_rectangle([0, 0, w2 - 1, h2 - 1], radius=P(8), fill=(255, 255, 255, 20))
        color = (255, 255, 255, 245) if hover else (163, 185, 211, 238)
        cx = cy = w2 // 2
        width = max(1, P(1.35))
        if kind == "close":
            half = P(4.8)
            draw.line([(cx - half, cy - half), (cx + half, cy + half)], fill=color, width=width)
            draw.line([(cx - half, cy + half), (cx + half, cy - half)], fill=color, width=width)
        else:
            half = P(5.4)
            draw.rounded_rectangle([cx - half, cy - max(1, P(0.8)), cx + half, cy + max(1, P(0.8))],
                                   radius=max(1, P(0.8)), fill=color)
        return make_photo(image, w, h)

    def build_hint_panel_photo():
        logical_w, logical_h = 896, 36
        w, h = S(logical_w), S(logical_h)
        w2, h2 = w * SS, h * SS
        image = Image.new("RGBA", (w2, h2), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle([0, 0, w2 - 1, h2 - 1], radius=P(12),
                               fill=(255, 255, 255, 7), outline=(255, 255, 255, 14), width=P(1))
        cx, cy, r = P(24), P(18), P(8)
        accent = (99, 243, 227, 228)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(99, 243, 227, 20),
                     outline=(99, 243, 227, 58), width=max(1, P(1)))
        draw.ellipse([cx - P(0.95), cy - P(4.7), cx + P(0.95), cy - P(2.8)], fill=accent)
        draw.rounded_rectangle([cx - P(0.8), cy - P(1.4), cx + P(0.8), cy + P(4.4)],
                               radius=P(0.8), fill=accent)
        return make_photo(image, w, h)

    def build_audio_badge_photo():
        text = "VB-Audio 内录 · 结束恢复"
        fs = FP(10.8) * SS
        font = pil_font(fs, bold=False)
        probe = ImageDraw.Draw(Image.new("RGBA", (4, 4), (0, 0, 0, 0)))
        tw = probe.textlength(text, font=font)
        pad = P(11)
        bars_w = P(14)
        gap = P(6)
        h2 = P(28)
        w2 = int(round(pad + bars_w + gap + tw + pad))
        image = Image.new("RGBA", (w2, h2), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle([0, 0, w2 - 1, h2 - 1], radius=h2 // 2,
                               fill=(99, 243, 227, 10), outline=(99, 243, 227, 36), width=P(1))
        cy = h2 // 2
        bx = pad + P(2)
        bars = (P(6), P(11), P(8))
        for i, bh in enumerate(bars):
            x0 = bx + P(i * 3.6)
            draw.rounded_rectangle([x0, cy - bh // 2, x0 + P(2), cy - bh // 2 + bh],
                                   radius=P(1), fill=(124, 240, 231, 235))
        draw.text((pad + bars_w + gap, cy), text, font=font, fill=(137, 164, 194, 255), anchor="lm")
        return make_photo(image, max(1, int(round(w2 / SS))), max(1, int(round(h2 / SS))))

    def build_env_pill_photo(text, ok=True):
        fs = FP(11) * SS
        font = pil_font(fs, bold=False)
        probe = ImageDraw.Draw(Image.new("RGBA", (4, 4), (0, 0, 0, 0)))
        tw = probe.textlength(text, font=font)
        dot = P(6)
        gap = P(7)
        padx = P(12)
        h2 = P(28)
        w2 = int(round(padx + dot + gap + tw + padx))
        image = Image.new("RGBA", (w2, h2), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        if ok:
            text_col, bg, border, dot_col = (150, 236, 206, 255), (72, 220, 159, 18), (72, 220, 159, 56), (78, 226, 162, 255)
        else:
            text_col, bg, border, dot_col = (255, 179, 179, 255), (255, 120, 120, 20), (255, 120, 120, 64), (255, 120, 120, 255)
        draw.rounded_rectangle([0, 0, w2 - 1, h2 - 1], radius=h2 // 2, fill=bg, outline=border, width=P(1))
        cy = h2 // 2
        draw.ellipse([padx, cy - dot // 2, padx + dot - 1, cy - dot // 2 + dot - 1], fill=dot_col)
        draw.text((padx + dot + gap, cy), text, font=font, fill=text_col, anchor="lm")
        return make_photo(image, max(1, int(round(w2 / SS))), max(1, int(round(h2 / SS))))

    # ------------------------------------------------------------------
    # 主画布与静态界面
    # ------------------------------------------------------------------
    canvas = tk.Canvas(root, width=W, height=H, highlightthickness=0, bd=0, bg="#09111e")
    canvas.pack(fill="both", expand=True)

    bg_photo = build_background_photo()
    canvas.create_image(0, 0, anchor="nw", image=bg_photo)

    TITLEBAR_H = 42
    PAD_X = 32
    mode_y = 146
    mode_h = 104
    mode_w_left = 402
    mode_w_right = 478
    mode_gap = 16
    mode_x_left = PAD_X
    mode_x_right = PAD_X + mode_w_left + mode_gap
    controls_y = 264
    hint_y = 310
    hint_h = 36
    log_title_y = 356
    log_card_y = 382
    log_card_bottom = 674
    log_card_h = log_card_bottom - log_card_y

    # 自定义标题栏：LOGO + 标题文字 + 最小化/关闭按钮（无系统外框）
    tb_logo = load_logo_photo(18)
    canvas.create_image(S(18), S(21), anchor="w", image=tb_logo)
    canvas.create_text(S(44), S(21), text="E听说助手", anchor="w", fill="#e7f2ff", font=tk_font(12, bold=True))

    close_w = S(28)
    close_x = W - S(14) - close_w
    close_y = S(7)
    min_x = close_x - S(6) - close_w
    min_y = close_y
    title_btn_hover = {"close": False, "min": False}
    close_photos = {"normal": build_title_button_photo("close", False), "hover": build_title_button_photo("close", True)}
    min_photos = {"normal": build_title_button_photo("min", False), "hover": build_title_button_photo("min", True)}
    close_item = canvas.create_image(close_x, close_y, anchor="nw", image=close_photos["normal"], tags=("btn_close",))
    min_item = canvas.create_image(min_x, min_y, anchor="nw", image=min_photos["normal"], tags=("btn_min",))

    def hit_window_button(x, y):
        return (close_x <= x < close_x + close_w and close_y <= y < close_y + close_w) or \
               (min_x <= x < min_x + close_w and min_y <= y < min_y + close_w)

    drag_state = {"active": False, "dx": 0, "dy": 0}

    def on_canvas_press(event):
        if event.y <= S(TITLEBAR_H) and not hit_window_button(event.x, event.y):
            drag_state["active"] = True
            drag_state["dx"] = event.x_root - root.winfo_x()
            drag_state["dy"] = event.y_root - root.winfo_y()
            canvas.configure(cursor="fleur")

    def on_canvas_drag(event):
        if not drag_state["active"]:
            return
        nx = event.x_root - drag_state["dx"]
        ny = event.y_root - drag_state["dy"]
        nx = max(wa[0], min(nx, wa[2] - W))
        ny = max(wa[1], min(ny, wa[3] - H))
        root.geometry("+%d+%d" % (nx, ny))

    def on_canvas_release(event):
        if drag_state["active"]:
            drag_state["active"] = False
            canvas.configure(cursor="arrow")

    canvas.bind("<ButtonPress-1>", on_canvas_press, add="+")
    canvas.bind("<B1-Motion>", on_canvas_drag, add="+")
    canvas.bind("<ButtonRelease-1>", on_canvas_release, add="+")

    # 顶部标题 + 渐变字
    title_photo = gradient_text_photo(
        "E听说助手", 36,
        [(0.0, (241, 253, 255, 255)), (0.46, (123, 245, 230, 255)), (1.0, (119, 170, 255, 255))],
    )
    title_x, title_y = S(PAD_X), S(58)
    canvas.create_image(title_x, title_y, anchor="nw", image=title_photo)
    path_font = tk_font(11.5)
    path_text = "程序目录：" + APP_DIR

    def ellipsize(text, font, max_width):
        if font.measure(text) <= max_width:
            return text
        suffix = "…"
        while len(text) > 2 and font.measure(text + suffix) > max_width:
            text = text[:-1]
        return text + suffix

    path_y = title_y + title_photo.height() + S(6)
    canvas.create_text(S(PAD_X), path_y, text=ellipsize(path_text, path_font, W - S(PAD_X) * 2),
                       anchor="nw", fill="#7f96b4", font=path_font)

    # Node 环境胶囊（右上角）
    env_state = {"item": None, "photo": None}

    def update_env_pill():
        node_path = getattr(root, "_node_path", None)
        source = getattr(root, "_node_source", "") or ""
        if node_path:
            if "内置" in source:
                pill_text = "Node 就绪 · 内置运行时"
            elif "系统" in source:
                pill_text = "Node 就绪 · 系统已安装"
            elif "自动" in source:
                pill_text = "Node 就绪 · 自动安装完成"
            else:
                pill_text = "Node 就绪"
            photo = build_env_pill_photo(pill_text, ok=True)
        else:
            photo = build_env_pill_photo("Node 未就绪", ok=False)
        env_state["photo"] = photo
        if env_state["item"] is None:
            env_state["item"] = canvas.create_image(W - S(PAD_X), S(65), anchor="ne", image=photo)
        else:
            canvas.itemconfigure(env_state["item"], image=photo)

    update_env_pill()

    # 两张模式卡片（整卡图片绘制，含渐变、圆角、图标与文字）
    mode_hover = {"choice": False, "mock": False}
    running_state = {"value": False}
    mode_photos = {
        "choice": {state: build_mode_photo("choice", state, mode_w_left, mode_h)
                   for state in ("normal", "hover", "disabled")},
        "mock": {state: build_mode_photo("mock", state, mode_w_right, mode_h)
                 for state in ("normal", "hover", "disabled")},
    }
    mode_items = {
        "choice": canvas.create_image(S(mode_x_left), S(mode_y), anchor="nw",
                                      image=mode_photos["choice"]["normal"], tags=("mode_choice",)),
        "mock": canvas.create_image(S(mode_x_right), S(mode_y), anchor="nw",
                                    image=mode_photos["mock"]["normal"], tags=("mode_mock",)),
    }

    # 停止运行按钮
    stop_hover = {"value": False}
    stop_photos = {
        "disabled": build_stop_photo("disabled"),
        "normal": build_stop_photo("normal"),
        "hover": build_stop_photo("hover"),
    }
    stop_item = canvas.create_image(S(PAD_X), S(controls_y), anchor="nw",
                                    image=stop_photos["disabled"], tags=("stop_btn",))

    # 状态点与状态文字
    status_cy = controls_y + 17
    status_dot = canvas.create_oval(
        S(156), S(status_cy - 3.5), S(156 + 7), S(status_cy + 3.5),
        fill="#ffd166", outline="",
    )
    status_text = canvas.create_text(S(169), S(status_cy), text="状态：就绪，请选择模式",
                                     anchor="w", fill="#ffd166", font=tk_font(12.5, bold=True))

    # 右侧音频胶囊
    audio_badge_photo = build_audio_badge_photo()
    canvas.create_image(W - S(PAD_X), S(controls_y + 3), anchor="ne", image=audio_badge_photo)

    # 提示条
    hint_photo = build_hint_panel_photo()
    canvas.create_image(S(PAD_X), S(hint_y), anchor="nw", image=hint_photo)
    canvas.create_text(
        S(PAD_X + 42), S(hint_y + hint_h / 2.0),
        text="提示：运行前请先打开并登录「讯飞E听说」。标准答案音频保存在 music，日志和报错保存在 log。",
        anchor="w", fill="#8ea3be", font=tk_font(11),
    )

    # 日志卡片标题与背景
    canvas.create_text(S(PAD_X), S(log_title_y), text="运行日志", anchor="nw",
                       fill="#aecdf1", font=tk_font(12.5, bold=True))
    canvas.create_text(W - S(PAD_X), S(log_title_y + 1), text="log\\main.log", anchor="ne",
                       fill="#647c9c", font=tk_font(10, mono=True))
    log_panel_photo = rounded_panel_photo(
        896, log_card_h, 16,
        [(0.0, (8, 18, 32, 255)), (1.0, (6, 14, 26, 255))],
        border=(125, 165, 230, 30), border_width=1.0, horizontal=False,
    )
    canvas.create_image(S(PAD_X), S(log_card_y), anchor="nw", image=log_panel_photo)

    # 日志文本区：真实的 tk.Text，可滚动、可选中复制
    LOG_BG = "#07101d"
    log_text_x = S(PAD_X + 18)
    log_text_y = S(log_card_y + 16)
    log_text_w = S(896 - 36 - 16)
    log_text_h = S(log_card_h - 32)
    txt = tk.Text(
        root, bg=LOG_BG, fg="#b9cce4", insertbackground="#d2e4fa",
        selectbackground="#1d4568", selectforeground="#ffffff",
        font=tk_font(11, mono=True), relief="flat", bd=0, highlightthickness=0,
        wrap="word", state="disabled", padx=0, pady=0,
        spacing1=S(2), spacing2=S(3), spacing3=S(2), cursor="xterm", takefocus=1,
    )
    canvas.create_window(log_text_x, log_text_y, anchor="nw", window=txt,
                         width=log_text_w, height=log_text_h)

    sb_w = S(8)
    sb_h = S(log_card_h - 32)
    sb_x = log_text_x + log_text_w + S(8)
    sb_y = log_text_y
    sb = tk.Canvas(root, bg=LOG_BG, highlightthickness=0, bd=0, width=sb_w, height=sb_h, cursor="arrow")
    canvas.create_window(sb_x, sb_y, anchor="nw", window=sb, width=sb_w, height=sb_h)
    sb_center = sb_w // 2
    sb_top = S(6)
    sb_bottom = sb_h - S(6)
    sb_track = sb.create_line(sb_center, sb_top, sb_center, sb_bottom,
                              fill="#122842", width=max(2, S(4)), capstyle="round")
    sb_thumb = sb.create_line(sb_center, sb_top, sb_center, sb_top + 1,
                              fill="#2e547d", width=max(2, S(4)), capstyle="round", state="hidden")
    scroll_state = {"first": 0.0, "last": 1.0, "thumb_top": sb_top, "thumb_len": 0,
                    "drag": False, "offset": 0}

    def update_scrollbar(first, last):
        try:
            first = max(0.0, min(1.0, float(first)))
            last = max(0.0, min(1.0, float(last)))
        except Exception:
            return
        scroll_state["first"] = first
        scroll_state["last"] = last
        vis = max(0.0, last - first)
        track_len = sb_bottom - sb_top
        if vis >= 0.999 or track_len <= 0:
            sb.itemconfigure(sb_thumb, state="hidden")
            scroll_state["thumb_len"] = 0
            return
        thumb_len = max(S(24), track_len * vis)
        usable = track_len - thumb_len
        denom = max(1e-9, 1.0 - vis)
        top = sb_top + usable * max(0.0, min(1.0, first / denom))
        scroll_state["thumb_top"] = top
        scroll_state["thumb_len"] = thumb_len
        sb.coords(sb_thumb, sb_center, top, sb_center, top + thumb_len)
        sb.itemconfigure(sb_thumb, state="normal")

    def sb_on_press(event):
        if scroll_state["thumb_len"] <= 0:
            return
        top = scroll_state["thumb_top"]
        length = scroll_state["thumb_len"]
        if top <= event.y <= top + length:
            scroll_state["offset"] = event.y - top
        else:
            scroll_state["offset"] = length / 2.0
        scroll_state["drag"] = True
        sb_on_drag(event)

    def sb_on_drag(event):
        if not scroll_state["drag"] or scroll_state["thumb_len"] <= 0:
            return
        vis = max(0.0, min(1.0, scroll_state["last"] - scroll_state["first"]))
        if vis >= 0.999:
            return
        length = scroll_state["thumb_len"]
        usable = (sb_bottom - sb_top) - length
        if usable <= 0:
            return
        top = event.y - scroll_state["offset"]
        top = max(sb_top, min(top, sb_bottom - length))
        fraction = (top - sb_top) / usable
        txt.yview_moveto(fraction * (1.0 - vis))

    def sb_on_release(event):
        scroll_state["drag"] = False

    sb.bind("<ButtonPress-1>", sb_on_press)
    sb.bind("<B1-Motion>", sb_on_drag)
    sb.bind("<ButtonRelease-1>", sb_on_release)

    def on_mousewheel(event):
        if event.delta:
            txt.yview_scroll(int(-event.delta / 120), "units")
            return "break"

    txt.bind("<MouseWheel>", on_mousewheel)
    sb.bind("<MouseWheel>", on_mousewheel)
    txt.configure(yscrollcommand=update_scrollbar)

    for tag_name, color in (
        ("time", "#5f7c9e"), ("info", "#58d7b2"), ("warn", "#ffcf70"),
        ("error", "#ff9a9a"), ("msg", "#b9cce4"), ("raw", "#9fb6d1"),
    ):
        txt.tag_configure(tag_name, foreground=color)

    LOG_LINE_RE = re.compile(r"^\[(\d{2}:\d{2}:\d{2})\]\s+\[(INFO|WARN|ERROR)\]\s?(.*)$")
    ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

    def insert_log_text(text, raw_mode=False):
        if not text:
            return
        body = ANSI_RE.sub("", str(text))
        try:
            txt.configure(state="normal")
            for chunk in body.splitlines(keepends=True):
                line = chunk.rstrip("\r\n")
                newline = "\n" if chunk.endswith(("\n", "\r")) else ""
                match = LOG_LINE_RE.match(line)
                if match:
                    ts, level, msg = match.groups()
                    level_tag = {"INFO": "info", "WARN": "warn", "ERROR": "error"}.get(level, "msg")
                    txt.insert("end", "[%s] " % ts, "time")
                    txt.insert("end", "[%s] " % level, level_tag)
                    txt.insert("end", msg + newline, "msg")
                elif raw_mode:
                    txt.insert("end", chunk, "raw")
                else:
                    txt.insert("end", chunk, "raw")
            txt.see("end")
        except Exception:
            pass
        finally:
            try:
                txt.configure(state="disabled")
            except Exception:
                pass

    def ui_log(msg, level="INFO"):
        line = f"[{now()}] [{level}] {msg}"
        file_log(line, MAIN_LOG)
        insert_log_text(line + "\n")

    def ui_raw(text):
        if not text:
            return
        insert_log_text(text, raw_mode=True)

    # 字体颜色工具
    STATUS_COLOR = {
        "idle": "#ffd166", "warn": "#ffd166", "running": "#86e8c3",
        "done": "#86e8c3", "error": "#ff9a9a",
    }

    def set_status(text, tone="idle"):
        color = STATUS_COLOR.get(tone, STATUS_COLOR["idle"])
        canvas.itemconfigure(status_text, text=text, fill=color)
        canvas.itemconfigure(status_dot, fill=color)

    def refresh_mode_card(kind):
        if running_state["value"]:
            state = "disabled"
        elif mode_hover[kind]:
            state = "hover"
        else:
            state = "normal"
        canvas.itemconfigure(mode_items[kind], image=mode_photos[kind][state])

    def refresh_stop_button():
        if running_state["value"]:
            state = "hover" if stop_hover["value"] else "normal"
        else:
            state = "disabled"
        canvas.itemconfigure(stop_item, image=stop_photos[state])

    def set_running(running):
        running_state["value"] = bool(running)
        mode_hover["choice"] = False
        mode_hover["mock"] = False
        stop_hover["value"] = False
        refresh_mode_card("choice")
        refresh_mode_card("mock")
        refresh_stop_button()
        canvas.configure(cursor="arrow")

    def on_mode_enter(kind):
        if running_state["value"]:
            return
        mode_hover[kind] = True
        refresh_mode_card(kind)
        canvas.configure(cursor="hand2")

    def on_mode_leave(kind):
        mode_hover[kind] = False
        refresh_mode_card(kind)
        if not running_state["value"]:
            canvas.configure(cursor="arrow")

    def on_mode_click(kind):
        if not running_state["value"]:
            start_bot(kind)

    def on_stop_enter(event=None):
        if not running_state["value"]:
            return
        stop_hover["value"] = True
        refresh_stop_button()
        canvas.configure(cursor="hand2")

    def on_stop_leave(event=None):
        stop_hover["value"] = False
        refresh_stop_button()
        if not mode_hover["choice"] and not mode_hover["mock"]:
            canvas.configure(cursor="arrow")

    def on_stop_click(event=None):
        if running_state["value"]:
            stop_bot(True)

    for kind, tag in (("choice", "mode_choice"), ("mock", "mode_mock")):
        canvas.tag_bind(tag, "<Enter>", lambda e, k=kind: on_mode_enter(k))
        canvas.tag_bind(tag, "<Leave>", lambda e, k=kind: on_mode_leave(k))
        canvas.tag_bind(tag, "<Button-1>", lambda e, k=kind: on_mode_click(k))
    canvas.tag_bind("stop_btn", "<Enter>", on_stop_enter)
    canvas.tag_bind("stop_btn", "<Leave>", on_stop_leave)
    canvas.tag_bind("stop_btn", "<Button-1>", on_stop_click)

    out_state = {"proc": None, "mode": "", "out": "", "err": "", "out_pos": 0, "err_pos": 0}
    session_state = {"used": False}

    def read_new(path, pos):
        if not path or not os.path.exists(path):
            return "", pos
        try:
            with open(path, "rb") as f:
                f.seek(0, os.SEEK_END)
                size = f.tell()
                if size <= pos:
                    return "", pos
                f.seek(pos)
                data = f.read()
                return data.decode("utf-8", errors="replace"), pos + len(data)
        except Exception:
            return "", pos

    def start_bot(mode):
        try:
            if out_state["proc"] is not None and out_state["proc"].poll() is None:
                return
            node_path = getattr(root, "_node_path", None)
            if not node_path or not os.path.isfile(node_path):
                messagebox.showwarning(APP_NAME, "未检测到可用的 Node.js，且自动安装失败。请检查网络后重试。", parent=root)
                ui_log("Node.js 不可用，无法运行", "ERROR")
                return
            if not ets_running():
                messagebox.showwarning(APP_NAME, "未检测到「讯飞E听说」，请先打开并登录它，再点击运行。", parent=root)
                ui_log("未检测到讯飞E听说进程，已取消运行", "WARN")
                return
            if mode == "choice":
                script = os.path.join(APP_DIR, "scripts", "bot.mjs")
                out_file = os.path.join(LOG_DIR, "choice_out.log")
                err_file = os.path.join(LOG_DIR, "choice_err.log")
                mode_name = "选择题模式"
            else:
                script = os.path.join(APP_DIR, "scripts", "listening_bot.mjs")
                out_file = os.path.join(LOG_DIR, "mock_out.log")
                err_file = os.path.join(LOG_DIR, "mock_err.log")
                mode_name = "模考模式"
            for f in (out_file, err_file):
                try:
                    if os.path.exists(f):
                        os.remove(f)
                except Exception:
                    pass
            ui_log(f"启动 {mode_name} ...")
            set_status(f"状态：正在运行（{mode_name}）", "running")
            env = os.environ.copy()
            env["PYTHONIOENCODING"] = "utf-8"
            with open(out_file, "wb") as fo, open(err_file, "wb") as fe:
                proc = subprocess.Popen([node_path, script], cwd=APP_DIR,
                                        stdout=fo, stderr=fe, stdin=subprocess.DEVNULL,
                                        env=env, creationflags=CREATE_NO_WINDOW)
            out_state.update({"proc": proc, "mode": mode_name, "out": out_file, "err": err_file,
                              "out_pos": 0, "err_pos": 0})
            session_state["used"] = True
            set_running(True)
        except Exception as e:
            ui_log(f"启动失败：{e}", "ERROR")
            file_log(f"[{now()}] [ERROR] start_bot: {traceback.format_exc()}", ERROR_LOG)
            set_status("状态：启动失败，请看日志", "error")
            messagebox.showerror(APP_NAME, f"启动失败：{e}", parent=root)

    def stop_bot(manual=True):
        proc = out_state.get("proc")
        if proc is not None and proc.poll() is None:
            try:
                subprocess.run(["taskkill.exe", "/PID", str(proc.pid), "/T", "/F"],
                               creationflags=CREATE_NO_WINDOW, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception:
                pass
        for name in ("ttsplay.exe", "ttsplay2.exe"):
            try:
                subprocess.run(["taskkill.exe", "/IM", name, "/F"],
                               creationflags=CREATE_NO_WINDOW, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception:
                pass
        try:
            restore = os.path.join(APP_DIR, "tools", "audio_to_realtek.ps1")
            if os.path.isfile(restore):
                subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", restore],
                               creationflags=CREATE_NO_WINDOW, timeout=15)
        except Exception:
            pass
        if manual:
            ui_log("用户手动停止运行", "WARN")
            set_status("状态：已停止", "warn")
        out_state["proc"] = None
        set_running(False)

    def poll():
        try:
            proc = out_state.get("proc")
            if proc is not None:
                txt_out, out_state["out_pos"] = read_new(out_state["out"], out_state["out_pos"])
                if txt_out:
                    ui_raw(txt_out)
                txt_err, out_state["err_pos"] = read_new(out_state["err"], out_state["err_pos"])
                if txt_err:
                    ui_raw("\n[stderr] " + txt_err)
                if proc.poll() is not None:
                    txt_out, out_state["out_pos"] = read_new(out_state["out"], out_state["out_pos"])
                    if txt_out:
                        ui_raw(txt_out)
                    txt_err, out_state["err_pos"] = read_new(out_state["err"], out_state["err_pos"])
                    if txt_err:
                        ui_raw("\n[stderr] " + txt_err)
                    code = proc.returncode
                    mode = out_state.get("mode", "")
                    if code != 0:
                        ui_log(f"{mode} 结束，退出码 {code}，详见 log\\{os.path.basename(out_state.get('err', ''))}", "ERROR")
                        file_log(f"[{now()}] [ERROR] {mode} exit code {code}", ERROR_LOG)
                        set_status("状态：运行结束但有错误，请看日志", "error")
                    else:
                        ui_log(f"{mode} 运行结束，退出码 0")
                        set_status("状态：运行完成", "done")
                    out_state["proc"] = None
                    set_running(False)
        except Exception:
            file_log(f"[{now()}] [ERROR] poll: {traceback.format_exc()}", ERROR_LOG)
        root.after(300, poll)

    def on_close():
        try:
            proc = out_state.get("proc")
            # 仅在本次确实运行过脚本时才执行停止与音频恢复；
            # 从未运行过就直接关闭，避免无意义的 PowerShell 等待。
            if (proc is not None and proc.poll() is None) or session_state["used"]:
                stop_bot(manual=False)
        except Exception:
            pass
        try:
            root.destroy()
        except Exception:
            pass

    # ---- 标题栏按钮交互 ----
    def on_close_enter(event=None):
        title_btn_hover["close"] = True
        canvas.itemconfigure(close_item, image=close_photos["hover"])
        canvas.configure(cursor="hand2")

    def on_close_leave(event=None):
        title_btn_hover["close"] = False
        canvas.itemconfigure(close_item, image=close_photos["normal"])
        canvas.configure(cursor="arrow")

    def on_min_enter(event=None):
        title_btn_hover["min"] = True
        canvas.itemconfigure(min_item, image=min_photos["hover"])
        canvas.configure(cursor="hand2")

    def on_min_leave(event=None):
        title_btn_hover["min"] = False
        canvas.itemconfigure(min_item, image=min_photos["normal"])
        canvas.configure(cursor="arrow")

    def on_min_click(event=None):
        minimize_borderless_window(root)

    def on_close_click(event=None):
        on_close()

    canvas.tag_bind("btn_close", "<Enter>", on_close_enter)
    canvas.tag_bind("btn_close", "<Leave>", on_close_leave)
    canvas.tag_bind("btn_close", "<Button-1>", on_close_click)
    canvas.tag_bind("btn_min", "<Enter>", on_min_enter)
    canvas.tag_bind("btn_min", "<Leave>", on_min_leave)
    canvas.tag_bind("btn_min", "<Button-1>", on_min_click)

    root.protocol("WM_DELETE_WINDOW", on_close)

    # ------------------------------------------------------------------
    # 启动日志与初始状态
    # ------------------------------------------------------------------
    for line in startup_logs:
        insert_log_text(line + "\n")

    node_path = getattr(root, "_node_path", None)
    ui_log("========== E听说助手启动 ==========")
    ui_log(f"程序目录：{APP_DIR}")
    ui_log(f"music 目录：{MUSIC_DIR}")
    ui_log(f"log 目录：{LOG_DIR}")
    if node_path:
        ui_log(f"Node.js 可用：{node_path}（{getattr(root, '_node_source', '')}）")
    else:
        ui_log("Node.js 不可用，请联网后重试自动安装", "ERROR")
    if ets_running():
        ui_log("已检测到 讯飞E听说 正在运行")
    else:
        ui_log("提示：当前未检测到 讯飞E听说，请先打开并登录后再运行", "WARN")

    set_status("状态：就绪，请选择模式", "idle")
    set_running(False)
    root.after(300, poll)

    # 显示窗口。overrideredirect 窗口在 Win11 上需要先显示一次，再短暂隐藏/显示，
    # 系统才会把任务栏按钮注册出来；这样最小化后才可以从任务栏恢复。
    root.update_idletasks()
    root.deiconify()
    root.lift()
    hwnd = apply_borderless_window(root)
    try:
        root.focus_force()
    except Exception:
        pass

    def _resume_after_taskbar_refresh():
        show_window(hwnd, 5)  # SW_SHOW
        try:
            root.lift()
            root.focus_force()
        except Exception:
            pass

    def _register_taskbar_button():
        try:
            if root.state() != "normal":
                return
            show_window(hwnd, 0)  # SW_HIDE
            root.after(80, _resume_after_taskbar_refresh)
        except Exception:
            pass

    if hwnd:
        root.after(160, _register_taskbar_button)

    root.mainloop()


def main():
    enable_modern_windows()
    for d in (MUSIC_DIR, LOG_DIR):
        try:
            if not os.path.isdir(d):
                os.makedirs(d, exist_ok=True)
                startup(f"已创建文件夹：{d}")
        except Exception as e:
            startup(f"创建目录失败 {d}: {e}", "ERROR")
    try:
        ensure_environment(lambda msg, level="INFO": startup(msg, level))
    except Exception as e:
        startup(f"初始化环境失败：{e}", "ERROR")
        file_log(f"[{now()}] [ERROR] init: {traceback.format_exc()}", ERROR_LOG)
    try:
        node_path, node_source = resolve_node(lambda msg, level="INFO": startup(msg, level))
    except Exception as e:
        node_path, node_source = None, f"检测失败: {e}"
        startup(f"Node 检测异常：{e}", "ERROR")
    # 传递到 GUI
    g = globals()
    g["NODE_PATH_RESOLVED"] = node_path
    g["NODE_SOURCE_RESOLVED"] = node_source
    if "--prepare-only" in sys.argv:
        print(json_dumps_safe({"app_dir": APP_DIR, "node": node_path, "source": node_source, "logs": startup_logs}))
        return 0
    # 将 node 写入 Tk root 对象属性
    import tkinter as tk
    orig_tk = tk.Tk
    class PatchedTk(orig_tk):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            self._node_path = g.get("NODE_PATH_RESOLVED")
            self._node_source = g.get("NODE_SOURCE_RESOLVED")
    tk.Tk = PatchedTk
    try:
        run_gui()
    finally:
        tk.Tk = orig_tk
    return 0

def json_dumps_safe(obj):
    import json
    return json.dumps(obj, ensure_ascii=False)

if __name__ == "__main__":
    try:
        sys.exit(main() or 0)
    except Exception:
        file_log(f"[{now()}] [FATAL] {traceback.format_exc()}", ERROR_LOG)
        raise
