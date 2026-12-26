# -*- coding: utf-8 -*-
"""E听说助手 - 单文件启动器（Python + tkinter + Pillow，自定义无边框现代化界面）"""
import os, sys, json, shutil, subprocess, time, threading, traceback, re, ctypes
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
CONFIG_FILE = os.path.join(APP_DIR, "config.json")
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


def load_config():
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_config(cfg):
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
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
    # 优先用进程快照直接判断，避免每次 tasklist 带来约 1 秒等待。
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


def vb_cable_installed():
    """通过注册表 MMDevices 判断是否安装了 VB-Audio Virtual Cable（CABLE Input/Output）。"""
    if os.name != "nt":
        return False
    try:
        import winreg
        for root in ("Render", "Capture"):
            try:
                k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                   r"SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\%s" % root)
            except OSError:
                continue
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(k, i)
                    i += 1
                except OSError:
                    break
                try:
                    pk = winreg.OpenKey(k, sub + r"\Properties")
                    j = 0
                    while True:
                        try:
                            _name, val, _typ = winreg.EnumValue(pk, j)
                            j += 1
                        except OSError:
                            break
                        if isinstance(val, str) and "CABLE" in val.upper():
                            return True
                except OSError:
                    pass
    except Exception:
        pass
    return False


# ---------------------------------------------------------------------------
# Windows 无边框窗口支持：DPI、任务栏按钮、DWM 圆角与边框色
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
    # DPI 缩放与窗口尺寸：以 980 × 720 为设计稿，按系统 DPI 等比缩放
    # ------------------------------------------------------------------
    try:
        dpi_scale = root.winfo_fpixels("1i") / 96.0
    except Exception:
        dpi_scale = 1.0
    dpi_scale = max(0.8, min(2.0, dpi_scale))
    wa = get_work_area(root)
    avail_w = max(640, wa[2] - wa[0])
    avail_h = max(480, wa[3] - wa[1])
    scale = min(dpi_scale, (avail_w - 32) / 980.0, (avail_h - 32) / 720.0)
    scale = max(0.72, min(1.8, round(scale * 20) / 20.0))
    fit_scale = min((avail_w - 16) / 980.0, (avail_h - 16) / 720.0)
    if scale > fit_scale:
        scale = max(0.72, fit_scale)

    W = max(1, int(round(980 * scale)))
    H = max(1, int(round(720 * scale)))

    # 窗口位置：优先恢复上次保存的位置（需在可用区域内）
    cfg = load_config()
    saved = cfg.get("window") if isinstance(cfg.get("window"), dict) else None
    WIN_X = wa[0] + max(0, (avail_w - W) // 2)
    WIN_Y = wa[1] + max(0, (avail_h - H) // 2)
    if saved:
        try:
            sx, sy = int(saved.get("x")), int(saved.get("y"))
            # 至少保留 120px 在屏幕内，避免窗口跑到屏幕外
            if sx + W - 120 > wa[0] and sx + 120 < wa[2] and sy >= wa[1] - 10 and sy + 60 < wa[3]:
                WIN_X = max(wa[0] - W + 160, min(sx, wa[2] - 160))
                WIN_Y = max(wa[1], min(sy, wa[3] - 60))
        except Exception:
            pass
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
        if len(photo_refs) > 400:
            del photo_refs[:200]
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
        size = max(2, target * SS)
        image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle([0, 0, size - 1, size - 1], radius=P(5), fill=rgba("#0b2037"))
        draw.rounded_rectangle([P(1.4), P(1.4), size - P(1.4) - 1, size - P(1.4) - 1],
                               radius=P(4), outline=rgba("#63f3e3", 200), width=P(1))
        draw.text((P(4.5), P(5.2)), "E", font=pil_font(FP(10) * SS, bold=True), fill=rgba("#63f3e3"), anchor="lm")
        return make_photo(image, target, target)

    # ------------------------------------------------------------------
    # 布局常量（设计稿 980 × 720）
    # ------------------------------------------------------------------
    TITLEBAR_H = 42
    PAD = 32
    CONTENT_W = 980 - PAD * 2  # 916
    MODE_Y = 146
    MODE_H = 106
    MODE_GAP = 16
    MODE_W_LEFT = 440
    MODE_W_RIGHT = CONTENT_W - MODE_W_LEFT - MODE_GAP  # 460
    MODE_X_LEFT = PAD
    MODE_X_RIGHT = PAD + MODE_W_LEFT + MODE_GAP
    CTRL_Y = 268
    STOP_W, STOP_H = 98, 34
    PROG_Y = 318
    PROG_H = 58
    LOG_TITLE_Y = 390
    LOG_CARD_Y = 414
    LOG_CARD_H = 282
    PROG_TRACK_X0 = PAD + 20
    PROG_TRACK_X1 = 980 - PAD - 20
    PROG_TRACK_W = PROG_TRACK_X1 - PROG_TRACK_X0  # 876
    PROG_TRACK_Y = PROG_Y + 43
    PROG_TRACK_H = 8

    # ------------------------------------------------------------------
    # 图像资源：背景、模式卡片、按钮、环境胶囊、进度条、Toast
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
        tb_h = S(TITLEBAR_H)
        od.rectangle([0, 0, W, tb_h], fill=(17, 30, 52, 188))
        od.line([(S(PAD), tb_h), (W - S(PAD), tb_h)], fill=(142, 184, 255, 30), width=max(1, S(1)))
        od.line([(S(PAD), 0), (W - S(PAD), 0)], fill=(255, 255, 255, 10), width=max(1, S(1)))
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
        ix, iy = P(20), P((logical_h - 44) / 2.0)
        size = P(44)
        bd.rounded_rectangle([ix, iy, ix + size, iy + size], radius=P(12),
                             fill=style["badge"], outline=style["badge_border"], width=P(1))
        if kind == "choice":
            points = [(22.5, 9), (11.5, 24.5), (18.7, 24.5), (16.4, 33.5), (28.2, 18.2), (21.2, 18.2)]
            poly = [(ix + P(2 + x), iy + P(2 + y)) for x, y in points]
            bd.polygon(poly, fill=style["icon"])
        else:
            centers = (10.0, 16.0, 22.0, 28.0, 34.0)
            heights = (11.0, 20.0, 28.0, 20.0, 11.0)
            for cx0, bh in zip(centers, heights):
                x0 = ix + P(2 + cx0 - 1.5)
                x1 = ix + P(2 + cx0 + 1.5)
                y0 = iy + P(2 + 22.0 - bh / 2.0)
                y1 = iy + P(2 + 22.0 + bh / 2.0)
                bd.rounded_rectangle([x0, y0, x1, y1], radius=P(1.5), fill=style["icon"])
        image = Image.alpha_composite(image, badge_layer)

        draw = ImageDraw.Draw(image)
        title_font = pil_font(FP(18.5) * SS, bold=True)
        sub_font = pil_font(FP(12) * SS, bold=False)
        tag_font = pil_font(FP(10.5) * SS, bold=False)
        draw.text((P(78), P(42)), "选择题模式" if kind == "choice" else "模考模式",
                  font=title_font, fill=style["title"], anchor="lm")
        draw.text((P(78), P(67)), "单词 PK · 自动答题" if kind == "choice" else "听说模拟套题 · 自动作答",
                  font=sub_font, fill=style["sub"], anchor="lm")
        # 右侧箭头提示
        ax = P(logical_w - 26)
        ay = P(logical_h / 2.0)
        ac = style["title"][:3] + (150,)
        draw.line([(ax - P(4), ay - P(5)), (ax + P(1), ay), (ax - P(4), ay + P(5))], fill=ac, width=max(1, P(1.8)), joint="curve")
        # 右上角小标签
        tag = "自动答题" if kind == "choice" else "自动内录"
        draw.text((P(logical_w - 40), P(22)), tag, font=tag_font, fill=style["sub"][:3] + (200,), anchor="rm")
        return make_photo(image, w, h)

    def build_stop_photo(state):
        logical_w, logical_h = STOP_W, STOP_H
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

    # 进度条：整条渐变 + 按百分比裁剪，带圆角端点
    prog_track_photo = rounded_panel_photo(
        PROG_TRACK_W, PROG_TRACK_H, PROG_TRACK_H / 2.0,
        [(0.0, (24, 44, 70, 255)), (1.0, (20, 38, 62, 255))],
        border=(125, 165, 230, 26), border_width=1.0, horizontal=True,
    )
    prog_full_w, prog_full_h = S(PROG_TRACK_W), S(PROG_TRACK_H)
    prog_full_w2, prog_full_h2 = prog_full_w * SS, prog_full_h * SS
    prog_bar_grad = gradient_image(prog_full_w2, prog_full_h2, [(0.0, (99, 243, 227, 255)), (0.55, (96, 196, 255, 255)), (1.0, (118, 150, 255, 255))], horizontal=True)

    def build_progress_fill_photo(pct, sweep=None):
        """pct: 0..1 填充比例；sweep: (a,b) 不确定态滑动窗口（0..1）"""
        h2 = prog_full_h2
        if sweep is not None:
            a, b = sweep
            x0 = int(round(prog_full_w2 * a))
            x1 = int(round(prog_full_w2 * b))
            x0 = max(0, min(prog_full_w2 - 2, x0))
            x1 = max(x0 + 2, min(prog_full_w2, x1))
            fillw2 = x1 - x0
            seg = prog_bar_grad.crop((x0, 0, x1, h2))
            mask = rounded_mask(fillw2, h2, h2 // 2)
            image = Image.new("RGBA", (fillw2, h2), (0, 0, 0, 0))
            image.paste(seg, (0, 0), mask)
        else:
            if pct <= 0:
                return None
            fillw2 = max(h2, int(round(prog_full_w2 * max(0.0, min(1.0, pct)))))
            seg = prog_bar_grad.crop((0, 0, fillw2, h2))
            mask = rounded_mask(fillw2, h2, h2 // 2)
            image = Image.new("RGBA", (fillw2, h2), (0, 0, 0, 0))
            image.paste(seg, (0, 0), mask)
        return make_photo(image, max(1, int(round(fillw2 / SS))), prog_full_h)

    def build_toast_photo(text, tone="info"):
        tones = {
            "info": ((99, 243, 227), (223, 250, 247)),
            "warn": ((255, 209, 102), (255, 236, 196)),
            "error": ((255, 154, 154), (255, 214, 214)),
            "ok": ((134, 232, 195), (214, 250, 236)),
        }
        accent, fg = tones.get(tone, tones["info"])
        font = pil_font(FP(12) * SS, bold=False)
        probe = ImageDraw.Draw(Image.new("RGBA", (4, 4), (0, 0, 0, 0)))
        tw = probe.textlength(text, font=font)
        padx = P(16)
        dot = P(8)
        gap = P(9)
        h2 = P(38)
        w2 = int(round(padx + dot + gap + tw + padx))
        # 阴影 + 主体
        pad = P(6)
        canvas_img = Image.new("RGBA", (w2 + pad * 2, h2 + pad * 2), (0, 0, 0, 0))
        shadow = Image.new("RGBA", (w2 + pad * 2, h2 + pad * 2), (0, 0, 0, 0))
        ImageDraw.Draw(shadow).rounded_rectangle([pad, pad + P(2), pad + w2 - 1, pad + h2 - 1 + P(2)], radius=h2 // 2, fill=(0, 0, 0, 120))
        shadow = shadow.filter(ImageFilter.GaussianBlur(radius=P(4)))
        canvas_img = Image.alpha_composite(canvas_img, shadow)
        body = Image.new("RGBA", (w2, h2), (0, 0, 0, 0))
        bd = ImageDraw.Draw(body)
        bd.rounded_rectangle([0, 0, w2 - 1, h2 - 1], radius=h2 // 2, fill=(19, 38, 62, 250), outline=accent + (130,), width=P(1))
        cy = h2 // 2
        bd.ellipse([padx, cy - dot // 2, padx + dot - 1, cy - dot // 2 + dot - 1], fill=accent + (255,))
        bd.text((padx + dot + gap, cy), text, font=font, fill=fg + (255,), anchor="lm")
        canvas_img.alpha_composite(body, (pad, pad))
        return make_photo(canvas_img, max(1, int(round((w2 + pad * 2) / SS))), max(1, int(round((h2 + pad * 2) / SS))))

    # ------------------------------------------------------------------
    # 主画布与静态界面
    # ------------------------------------------------------------------
    canvas = tk.Canvas(root, width=W, height=H, highlightthickness=0, bd=0, bg="#09111e")
    canvas.pack(fill="both", expand=True)

    bg_photo = build_background_photo()
    canvas.create_image(0, 0, anchor="nw", image=bg_photo)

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

    drag_state = {"active": False, "dx": 0, "dy": 0, "pending": None, "job": None}

    def _apply_drag():
        drag_state["job"] = None
        pos = drag_state["pending"]
        if not pos:
            return
        nx, ny = pos
        nx = max(wa[0] - W + 160, min(nx, wa[2] - 160))
        ny = max(wa[1], min(ny, wa[3] - 60))
        root.geometry("+%d+%d" % (nx, ny))

    def on_canvas_press(event):
        if event.y <= S(TITLEBAR_H) and not hit_window_button(event.x, event.y):
            drag_state["active"] = True
            drag_state["dx"] = event.x_root - root.winfo_x()
            drag_state["dy"] = event.y_root - root.winfo_y()
            canvas.configure(cursor="fleur")

    def on_canvas_drag(event):
        if not drag_state["active"]:
            return
        drag_state["pending"] = (event.x_root - drag_state["dx"], event.y_root - drag_state["dy"])
        # 16ms 节流，避免高频移动窗口造成卡顿
        if drag_state["job"] is None:
            drag_state["job"] = root.after(16, _apply_drag)

    def on_canvas_release(event):
        if drag_state["active"]:
            drag_state["active"] = False
            if drag_state["pending"]:
                _apply_drag()
            canvas.configure(cursor="arrow")

    canvas.bind("<ButtonPress-1>", on_canvas_press, add="+")
    canvas.bind("<B1-Motion>", on_canvas_drag, add="+")
    canvas.bind("<ButtonRelease-1>", on_canvas_release, add="+")

    # 顶部标题 + 渐变字 + 副标题
    title_photo = gradient_text_photo(
        "E听说助手", 34,
        [(0.0, (241, 253, 255, 255)), (0.46, (123, 245, 230, 255)), (1.0, (119, 170, 255, 255))],
    )
    title_x, title_y = S(PAD), S(52)
    canvas.create_image(title_x, title_y, anchor="nw", image=title_photo)
    path_font = tk_font(11)
    path_text = "程序目录：" + APP_DIR

    def ellipsize(text, font, max_width):
        if font.measure(text) <= max_width:
            return text
        suffix = "…"
        while len(text) > 2 and font.measure(text + suffix) > max_width:
            text = text[:-1]
        return text + suffix

    path_y = title_y + title_photo.height() + S(7)
    canvas.create_text(S(PAD), path_y, text=ellipsize(path_text, path_font, S(CONTENT_W * 0.52)),
                       anchor="nw", fill="#7f96b4", font=path_font)

    # 右上角环境胶囊：Node / E听说 / 虚拟声卡
    env_state = {"items": [], "photos": {}, "last": None}

    def update_env_pills(force=False):
        node_path = getattr(root, "_node_path", None)
        source = getattr(root, "_node_source", "") or ""
        if node_path:
            if "内置" in source:
                node_text = "Node 就绪 · 内置"
            elif "系统" in source:
                node_text = "Node 就绪 · 系统"
            elif "自动" in source:
                node_text = "Node 就绪 · 已安装"
            else:
                node_text = "Node 就绪"
            node_ok = True
        else:
            node_text, node_ok = "Node 未就绪", False
        ets_ok = ets_running()
        cable_ok = vb_cable_installed()
        spec = (
            ("node", node_text, node_ok),
            ("ets", "E听说 在线" if ets_ok else "E听说 未检测", ets_ok),
            ("cable", "虚拟声卡 就绪" if cable_ok else "虚拟声卡 未安装", cable_ok),
        )
        if not force and env_state["last"] == spec:
            return
        env_state["last"] = spec
        for item, _w in env_state["items"]:
            try:
                canvas.delete(item)
            except Exception:
                pass
        env_state["items"] = []
        env_state["photos"] = {}
        # 从右到左依次放置
        x_right = W - S(PAD)
        y_top = S(64)
        built = []
        for key, text, ok in reversed(spec):
            photo = build_env_pill_photo(text, ok)
            item = canvas.create_image(x_right, y_top, anchor="ne", image=photo)
            env_state["photos"][key] = photo
            built.insert(0, (item, photo.width()))
            x_right -= photo.width() + S(8)
        env_state["items"] = built

    update_env_pills(force=True)

    # 两张模式卡片（整卡图片绘制，含渐变、圆角、图标与文字）
    mode_hover = {"choice": False, "mock": False}
    running_state = {"value": False}
    mode_photos = {
        "choice": {state: build_mode_photo("choice", state, MODE_W_LEFT, MODE_H)
                   for state in ("normal", "hover", "disabled")},
        "mock": {state: build_mode_photo("mock", state, MODE_W_RIGHT, MODE_H)
                 for state in ("normal", "hover", "disabled")},
    }
    mode_items = {
        "choice": canvas.create_image(S(MODE_X_LEFT), S(MODE_Y), anchor="nw",
                                      image=mode_photos["choice"]["normal"], tags=("mode_choice",)),
        "mock": canvas.create_image(S(MODE_X_RIGHT), S(MODE_Y), anchor="nw",
                                    image=mode_photos["mock"]["normal"], tags=("mode_mock",)),
    }

    # 停止运行按钮
    stop_hover = {"value": False}
    stop_photos = {
        "disabled": build_stop_photo("disabled"),
        "normal": build_stop_photo("normal"),
        "hover": build_stop_photo("hover"),
    }
    stop_item = canvas.create_image(S(PAD), S(CTRL_Y), anchor="nw",
                                    image=stop_photos["disabled"], tags=("stop_btn",))

    # 状态点与状态文字
    status_cy = CTRL_Y + STOP_H / 2.0
    status_dot_x = PAD + STOP_W + 18
    status_dot = canvas.create_oval(
        S(status_dot_x), S(status_cy - 3.5), S(status_dot_x + 7), S(status_cy + 3.5),
        fill="#ffd166", outline="",
    )
    status_text = canvas.create_text(S(status_dot_x + 13), S(status_cy), text="状态：就绪，请选择模式",
                                     anchor="w", fill="#ffd166", font=tk_font(12.5, bold=True))

    # 右侧音频胶囊
    audio_badge_photo = build_audio_badge_photo()
    canvas.create_image(W - S(PAD), S(CTRL_Y + 3), anchor="ne", image=audio_badge_photo)

    # 进度卡片
    prog_panel_photo = rounded_panel_photo(
        CONTENT_W, PROG_H, 16,
        [(0.0, (13, 27, 46, 255)), (1.0, (9, 20, 35, 255))],
        border=(125, 165, 230, 34), border_width=1.0, horizontal=True,
    )
    canvas.create_image(S(PAD), S(PROG_Y), anchor="nw", image=prog_panel_photo)
    canvas.create_text(S(PAD + 20), S(PROG_Y + 19), text="任务进度", anchor="w",
                       fill="#aecdf1", font=tk_font(11, bold=True))
    prog_text = canvas.create_text(W - S(PAD + 20), S(PROG_Y + 19), text="等待开始", anchor="e",
                                   fill="#8ea3be", font=tk_font(10.5, mono=True))
    canvas.create_image(S(PROG_TRACK_X0), S(PROG_TRACK_Y), anchor="nw", image=prog_track_photo)
    prog_fill_item = canvas.create_image(S(PROG_TRACK_X0), S(PROG_TRACK_Y), anchor="nw", image=prog_track_photo)
    canvas.itemconfigure(prog_fill_item, state="hidden")

    # 日志卡片标题 + 工具栏按钮
    canvas.create_text(S(PAD), S(LOG_TITLE_Y), text="运行日志", anchor="w",
                       fill="#aecdf1", font=tk_font(12.5, bold=True))
    log_path_item = canvas.create_text(W - S(PAD), S(LOG_TITLE_Y), text="log\\main.log", anchor="e",
                                       fill="#647c9c", font=tk_font(10, mono=True))
    log_btns = {}

    def make_log_button(key, label, x_right):
        item = canvas.create_text(x_right, S(LOG_TITLE_Y), text=label, anchor="e",
                                  fill="#8fb4dd", font=tk_font(10.5), tags=("logbtn_" + key,))
        w = tk_font(10.5).measure(label)
        log_btns[key] = {"item": item, "x0": x_right - w - S(6), "x1": x_right + S(2)}

    make_log_button("open", "打开日志目录", W - S(PAD) - tk_font(10, mono=True).measure("log\\main.log") - S(18))
    make_log_button("clear", "清空", log_btns["open"]["x0"] - S(14))

    log_panel_photo = rounded_panel_photo(
        CONTENT_W, LOG_CARD_H, 16,
        [(0.0, (8, 18, 32, 255)), (1.0, (6, 14, 26, 255))],
        border=(125, 165, 230, 30), border_width=1.0, horizontal=False,
    )
    canvas.create_image(S(PAD), S(LOG_CARD_Y), anchor="nw", image=log_panel_photo)

    # 日志文本区：真实的 tk.Text，可滚动、可选中复制
    LOG_BG = "#07101d"
    log_text_x = S(PAD + 18)
    log_text_y = S(LOG_CARD_Y + 16)
    log_text_w = S(CONTENT_W - 36 - 16)
    log_text_h = S(LOG_CARD_H - 32)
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
    sb_h = S(LOG_CARD_H - 32)
    sb_x = log_text_x + log_text_w + S(8)
    sb_y = log_text_y
    sb = tk.Canvas(root, bg=LOG_BG, highlightthickness=0, bd=0, width=sb_w, height=sb_h, cursor="arrow")
    canvas.create_window(sb_x, sb_y, anchor="nw", window=sb, width=sb_w, height=sb_h)
    sb_center = sb_w // 2
    sb_top = S(6)
    sb_bottom = sb_h - S(6)
    sb_track = sb.create_line(sb_center, sb_top, sb_center, sb_bottom,
                              fill="#122842", width=max(2, S(4)), capstyle="round", state="hidden")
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
            sb.itemconfigure(sb_track, state="hidden")
            scroll_state["thumb_len"] = 0
            return
        sb.itemconfigure(sb_track, state="normal")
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

    def resync_scrollbar(event=None):
        try:
            update_scrollbar(*txt.yview())
        except Exception:
            pass

    txt.bind("<MouseWheel>", on_mousewheel)
    sb.bind("<MouseWheel>", on_mousewheel)
    txt.bind("<Configure>", resync_scrollbar)
    txt.configure(yscrollcommand=update_scrollbar)

    for tag_name, color in (
        ("time", "#5f7c9e"), ("info", "#58d7b2"), ("warn", "#ffcf70"),
        ("error", "#ff9a9a"), ("msg", "#b9cce4"), ("raw", "#9fb6d1"),
        ("ok", "#86e8c3"), ("play", "#7cc4ff"), ("step", "#c9a7ff"),
    ):
        txt.tag_configure(tag_name, foreground=color)

    LOG_LINE_RE = re.compile(r"^\[(\d{2}:\d{2}:\d{2})\]\s+\[(INFO|WARN|ERROR)\]\s?(.*)$")
    ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

    def classify_raw_line(line):
        if "✓" in line:
            return "ok"
        if "⚠" in line or "[WARN]" in line or "WARN " in line:
            return "warn"
        if "ERROR" in line or "Error" in line or "ERR " in line or "Traceback" in line or "[stderr]" in line:
            return "error"
        if "PLAY " in line or "TARGET WAV" in line or "SKIP next" in line:
            return "play"
        if "STEP " in line or "RECFILE" in line or "==== start" in line:
            return "step"
        return "raw"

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
                else:
                    txt.insert("end", chunk, classify_raw_line(line) if raw_mode else "raw")
            txt.see("end")
        except Exception:
            pass
        finally:
            try:
                txt.configure(state="disabled")
            except Exception:
                pass
            try:
                root.after_idle(resync_scrollbar)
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

    # ------------------------------------------------------------------
    # Toast 提示
    # ------------------------------------------------------------------
    toast_state = {"items": [], "after": None}

    def hide_toast():
        for it in toast_state["items"]:
            try:
                canvas.delete(it)
            except Exception:
                pass
        toast_state["items"] = []
        if toast_state["after"]:
            try:
                root.after_cancel(toast_state["after"])
            except Exception:
                pass
            toast_state["after"] = None

    def show_toast(msg, tone="info", ms=2800):
        try:
            hide_toast()
            photo = build_toast_photo(msg, tone)
            item = canvas.create_image(W // 2, H - S(20), anchor="s", image=photo, tags=("toast",))
            toast_state["items"] = [item]
            toast_state["photo"] = photo
            canvas.tag_raise(item)
            toast_state["after"] = root.after(ms, hide_toast)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # 状态与进度
    # ------------------------------------------------------------------
    STATUS_COLOR = {
        "idle": "#ffd166", "warn": "#ffd166", "running": "#86e8c3",
        "done": "#86e8c3", "error": "#ff9a9a", "stopped": "#ffcf70",
    }

    def set_status(text, tone="idle"):
        color = STATUS_COLOR.get(tone, STATUS_COLOR["idle"])
        canvas.itemconfigure(status_text, text=text, fill=color)
        canvas.itemconfigure(status_dot, fill=color)

    prog = {
        "running": False, "mode": "", "phase": "idle", "answered": 0, "total": 0,
        "records": 0, "steps": 0, "plays": 0, "start_ts": 0.0, "elapsed_ms": 0,
        "pct": 0.0, "target": 0.0, "sweep_phase": 0.0, "sweep": False,
        "photo": None, "last_key": None, "last_text": "", "final": "", "ok": False,
    }

    def progress_summary():
        if prog["phase"] == "idle" and not prog["running"]:
            return "等待开始"
        parts = []
        elapsed = prog["elapsed_ms"] if not prog["running"] else int((time.time() - prog["start_ts"]) * 1000)
        if prog["mode"] == "choice":
            if prog["total"]:
                parts.append(f"已答 {prog['answered']} / {prog['total']}")
            elif prog["answered"]:
                parts.append(f"已答 {prog['answered']}")
        else:
            if prog["phase"] == "tts":
                parts.append(f"准备音频 {prog['answered']} / {prog['total']}")
            elif prog["phase"] in ("exam", "done"):
                if prog["total"]:
                    parts.append(f"录音 {prog['records']} / {prog['total']}")
                else:
                    parts.append(f"录音 {prog['records']}")
                if prog["plays"]:
                    parts.append(f"播放 {prog['plays']}")
        if prog["phase"] != "idle":
            parts.append("用时 " + fmt_elapsed(elapsed))
        if prog["phase"] == "done":
            parts.append("已完成" if prog.get("ok") else "已停止")
        return " · ".join(parts) if parts else "等待开始"

    def fmt_elapsed(ms):
        s = max(0, int(ms / 1000))
        return "%02d:%02d" % (s // 60, s % 60)

    def reset_progress(mode=""):
        prog.update({"mode": mode, "phase": "idle", "answered": 0, "total": 0, "records": 0,
                     "steps": 0, "plays": 0, "elapsed_ms": 0, "pct": 0.0, "target": 0.0,
                     "sweep": False, "final": ""})
        prog["start_ts"] = time.time()

    def refresh_progress(force=False):
        text = progress_summary()
        if force or text != prog["last_text"]:
            prog["last_text"] = text
            canvas.itemconfigure(prog_text, text=text)
        key = None
        photo = None
        if prog["sweep"] and prog["running"]:
            phase = prog["sweep_phase"]
            # 宽度 30% 的高亮条从 -30% 滑到 100%
            a = phase * 1.35 - 0.35
            b = a + 0.30
            key = ("sweep", int(phase * 200))
            if key != prog["last_key"]:
                photo = build_progress_fill_photo(0, sweep=(a, b))
        else:
            pct = max(0.0, min(1.0, prog["pct"]))
            key = ("fill", int(round(pct * 600)))
            if key != prog["last_key"]:
                photo = build_progress_fill_photo(pct)
        if key != prog["last_key"]:
            prog["last_key"] = key
            if photo is None:
                canvas.itemconfigure(prog_fill_item, state="hidden")
            else:
                prog["photo"] = photo
                canvas.itemconfigure(prog_fill_item, image=photo, state="normal")

    def handle_event(tag, payload):
        if tag == "PROGRESS":
            mode = payload.get("mode", "")
            if mode != prog["mode"]:
                prog["mode"] = mode
            if mode == "choice":
                prog["phase"] = "exam"
                prog["answered"] = int(payload.get("answered", prog["answered"]) or 0)
                if payload.get("total"):
                    prog["total"] = int(payload["total"])
                if prog["total"]:
                    prog["target"] = min(1.0, prog["answered"] / float(prog["total"]))
                else:
                    prog["target"] = 0.05
                prog["sweep"] = False
            else:
                phase = payload.get("phase", "exam")
                prog["phase"] = phase
                if phase == "tts":
                    prog["answered"] = int(payload.get("done", 0) or 0)
                    total = int(payload.get("total", 0) or 0)
                    if total:
                        prog["total"] = total
                        prog["target"] = min(1.0, prog["answered"] / float(total))
                    prog["sweep"] = False
                else:
                    if prog["phase"] != "exam":
                        prog["pct"] = 0.0
                        prog["last_key"] = None
                    prog["records"] = int(payload.get("records", prog["records"]) or 0)
                    prog["steps"] = int(payload.get("steps", prog["steps"]) or 0)
                    prog["plays"] = int(payload.get("plays", prog["plays"]) or 0)
                    if prog["total"]:
                        prog["target"] = min(1.0, prog["records"] / float(prog["total"]))
                    prog["sweep"] = False
            if payload.get("elapsed"):
                prog["elapsed_ms"] = int(payload["elapsed"])
            refresh_progress(True)
        elif tag == "DONE":
            ok = bool(payload.get("ok"))
            prog["running"] = False
            prog["sweep"] = False
            prog["ok"] = ok
            if ok:
                prog["target"] = 1.0
            prog["final"] = payload.get("error", "") or ""
            refresh_progress(True)

    # ------------------------------------------------------------------
    # 模式卡片 / 按钮交互
    # ------------------------------------------------------------------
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

    # 日志工具栏按钮交互
    def on_logbtn_enter(key):
        canvas.itemconfigure(log_btns[key]["item"], fill="#cfe6ff")
        canvas.configure(cursor="hand2")

    def on_logbtn_leave(key):
        canvas.itemconfigure(log_btns[key]["item"], fill="#8fb4dd")
        canvas.configure(cursor="arrow")

    def clear_log():
        try:
            txt.configure(state="normal")
            txt.delete("1.0", "end")
            txt.configure(state="disabled")
        except Exception:
            pass
        show_toast("日志显示已清空", "info", 1600)

    def open_log_dir():
        try:
            os.makedirs(LOG_DIR, exist_ok=True)
            os.startfile(LOG_DIR)
        except Exception as e:
            show_toast("打开日志目录失败", "error")

    for key, cb in (("clear", clear_log), ("open", open_log_dir)):
        canvas.tag_bind("logbtn_" + key, "<Enter>", lambda e, k=key: on_logbtn_enter(k))
        canvas.tag_bind("logbtn_" + key, "<Leave>", lambda e, k=key: on_logbtn_leave(k))
        canvas.tag_bind("logbtn_" + key, "<Button-1>", lambda e, c=cb: c())

    out_state = {"proc": None, "mode": "", "mode_key": "", "out": "", "err": "", "out_pos": 0, "err_pos": 0,
                 "buf": "", "ebuf": ""}
    session_state = {"used": False, "last_done": None}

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

    def process_stream(chunk, key, is_err=False):
        if not chunk:
            return
        buf = out_state[key] + chunk
        lines = buf.split("\n")
        out_state[key] = lines.pop()
        for line in lines:
            line = line.rstrip("\r")
            if not line:
                continue
            if line.startswith("@@ "):
                try:
                    _tag, rest = line[3:].split(" ", 1)
                    handle_event(_tag, json.loads(rest))
                except Exception:
                    pass
                continue
            if is_err:
                ui_raw("[stderr] " + line + "\n")
            else:
                ui_raw(line + "\n")

    def flush_stream(key, is_err=False):
        rest = out_state[key].strip()
        out_state[key] = ""
        if rest:
            if is_err:
                ui_raw("[stderr] " + rest + "\n")
            else:
                ui_raw(rest + "\n")

    def start_bot(mode):
        try:
            if out_state["proc"] is not None and out_state["proc"].poll() is None:
                return
            node_path = getattr(root, "_node_path", None)
            if not node_path or not os.path.isfile(node_path):
                show_toast("未检测到可用的 Node.js，请检查网络后重试", "error")
                ui_log("Node.js 不可用，无法运行", "ERROR")
                return
            if not ets_running():
                show_toast("未检测到「讯飞E听说」，请先打开并登录后再运行", "warn")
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
            reset_progress("choice" if mode == "choice" else "mock")
            prog["running"] = True
            prog["phase"] = "exam"
            prog["sweep"] = True
            prog["last_key"] = None
            ui_log(f"启动 {mode_name} ...")
            set_status(f"状态：正在运行（{mode_name}）", "running")
            env = os.environ.copy()
            env["PYTHONIOENCODING"] = "utf-8"
            with open(out_file, "wb") as fo, open(err_file, "wb") as fe:
                proc = subprocess.Popen([node_path, script], cwd=APP_DIR,
                                        stdout=fo, stderr=fe, stdin=subprocess.DEVNULL,
                                        env=env, creationflags=CREATE_NO_WINDOW)
            out_state.update({"proc": proc, "mode": mode_name, "mode_key": mode, "out": out_file, "err": err_file,
                              "out_pos": 0, "err_pos": 0, "buf": "", "ebuf": ""})
            session_state["used"] = True
            session_state["last_done"] = None
            set_running(True)
            refresh_progress(True)
            show_toast(f"已启动 {mode_name}", "ok", 1800)
        except Exception as e:
            prog["running"] = False
            ui_log(f"启动失败：{e}", "ERROR")
            file_log(f"[{now()}] [ERROR] start_bot: {traceback.format_exc()}", ERROR_LOG)
            set_status("状态：启动失败，请看日志", "error")
            show_toast(f"启动失败：{e}", "error", 3600)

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
            set_status("状态：已停止", "stopped")
            show_toast("已停止运行，音频设备已恢复", "warn", 2200)
            prog["running"] = False
            prog["sweep"] = False
            prog["phase"] = "done"
            prog["ok"] = False
            refresh_progress(True)
        out_state["proc"] = None
        set_running(False)

    jobs = {"poll": None, "tick": None}
    closing = {"value": False}

    def poll():
        if closing["value"]:
            return
        try:
            proc = out_state.get("proc")
            if proc is not None:
                txt_out, out_state["out_pos"] = read_new(out_state["out"], out_state["out_pos"])
                if txt_out:
                    process_stream(txt_out, "buf", False)
                txt_err, out_state["err_pos"] = read_new(out_state["err"], out_state["err_pos"])
                if txt_err:
                    process_stream(txt_err, "ebuf", True)
                if proc.poll() is not None:
                    txt_out, out_state["out_pos"] = read_new(out_state["out"], out_state["out_pos"])
                    if txt_out:
                        process_stream(txt_out, "buf", False)
                    txt_err, out_state["err_pos"] = read_new(out_state["err"], out_state["err_pos"])
                    if txt_err:
                        process_stream(txt_err, "ebuf", True)
                    flush_stream("buf", False)
                    flush_stream("ebuf", True)
                    code = proc.returncode
                    mode = out_state.get("mode", "")
                    done = session_state.get("last_done") or {}
                    if code != 0:
                        reason = done.get("error") or f"退出码 {code}"
                        ui_log(f"{mode} 结束：{reason}，详见 log\\{os.path.basename(out_state.get('err', ''))}", "ERROR")
                        file_log(f"[{now()}] [ERROR] {mode} exit code {code}", ERROR_LOG)
                        set_status("状态：运行结束但有错误，请看日志", "error")
                        show_toast(f"{mode}异常结束，请查看日志", "error", 3200)
                    else:
                        ui_log(f"{mode} 运行结束，退出码 0")
                        set_status("状态：运行完成", "done")
                        show_toast(f"{mode} 运行完成", "ok", 2400)
                    out_state["proc"] = None
                    prog["running"] = False
                    prog["sweep"] = False
                    prog["phase"] = "done"
                    if not done:
                        prog["ok"] = (code == 0)
                    refresh_progress(True)
                    set_running(False)
        except Exception:
            file_log(f"[{now()}] [ERROR] poll: {traceback.format_exc()}", ERROR_LOG)
        if not closing["value"]:
            jobs["poll"] = root.after(150, poll)

    def tick():
        if closing["value"]:
            return
        try:
            if prog["running"]:
                now_ts = time.time()
                prog["elapsed_ms"] = int((now_ts - prog["start_ts"]) * 1000)
                if prog["sweep"]:
                    prog["sweep_phase"] = (prog["sweep_phase"] + 0.022) % 1.0
                else:
                    # 平滑逼近目标进度
                    if prog["pct"] < prog["target"]:
                        prog["pct"] = min(prog["target"], prog["pct"] + max(0.004, (prog["target"] - prog["pct"]) * 0.18))
                refresh_progress()
                # 运行中状态点呼吸效果
                pulse = 1.0 + 0.35 * (0.5 + 0.5 * (int(now_ts * 4) % 2))
                r = 3.5 * pulse
                cy = status_cy
                canvas.coords(status_dot, S(status_dot_x), S(cy - r), S(status_dot_x + r * 2), S(cy + r))
                jobs["tick"] = root.after(33, tick)
                return
            # 空闲：低频刷新环境胶囊
            tick_state["n"] += 1
            if tick_state["n"] % 40 == 0:
                update_env_pills()
            if tick_state["n"] % 2 == 0:
                refresh_progress()
        except Exception:
            pass
        if not closing["value"]:
            jobs["tick"] = root.after(120, tick)

    tick_state = {"n": 0}

    def on_close():
        if closing["value"]:
            return
        closing["value"] = True
        # 先取消所有 after 定时任务，避免销毁过程中回调继续访问已释放的 Tk 对象
        for key in ("poll", "tick"):
            jid = jobs.get(key)
            if jid:
                try:
                    root.after_cancel(jid)
                except Exception:
                    pass
                jobs[key] = None
        try:
            hide_toast()
        except Exception:
            pass
        try:
            proc = out_state.get("proc")
            if (proc is not None and proc.poll() is None) or session_state["used"]:
                stop_bot(manual=False)
        except Exception:
            pass
        try:
            cfg2 = load_config()
            cfg2["window"] = {"x": root.winfo_x(), "y": root.winfo_y()}
            save_config(cfg2)
        except Exception:
            pass
        # 只退出 mainloop，不在此处 destroy：销毁与 PhotoImage 释放交给主循环返回后的
        # 快速退出流程处理，避免 Tcl 在析构阶段触发 "alloc: invalid block" 致命错误。
        try:
            root.quit()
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
    root.bind("<Escape>", lambda e: stop_bot(True) if running_state["value"] else None)
    root.bind("<Control-l>", lambda e: clear_log())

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
    if not vb_cable_installed():
        ui_log("提示：未检测到 VB-Audio Virtual Cable，模考模式需要它才能静默内录", "WARN")

    set_status("状态：就绪，请选择模式", "idle")
    set_running(False)
    refresh_progress(True)
    jobs["poll"] = root.after(150, poll)
    jobs["tick"] = root.after(120, tick)

    # 显示窗口。overrideredirect 窗口在 Win11 上需要先显示一次，再短暂隐藏/显示，
    # 系统才会把任务栏按钮注册出来；这样最小化后才可以从任务栏恢复。
    root.update_idletasks()
    try:
        root.attributes("-alpha", 0.0)
    except Exception:
        pass
    root.deiconify()
    root.lift()
    hwnd = apply_borderless_window(root)
    try:
        root.focus_force()
    except Exception:
        pass

    def _fade_in(step=0):
        try:
            alpha = min(1.0, (step + 1) / 8.0)
            root.attributes("-alpha", alpha)
            if step < 7:
                root.after(16, lambda: _fade_in(step + 1))
        except Exception:
            pass

    root.after(10, _fade_in)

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
    # 主循环已退出：跳过 Tcl/Tk 与大量 PhotoImage 的 Python 析构，直接快速退出，
    # 彻底规避关闭窗口时偶发的 "alloc: invalid block" 致命错误弹窗。
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    except Exception:
        pass
    os._exit(0)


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
