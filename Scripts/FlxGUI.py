"""
FlxGUI.py — لوحة تحكم FlxAHK الحديثة (PySide6).

نافذة موحّدة بشريط جانبي بتصميم Obsidian Precision وأيقونات SVG متجهية
تستبدل نوافذ AHK القديمة لإدارة الاختصارات، موسّع النصوص، والإعدادات.
تعمل بشكل مستقل، وعند تشغيل Flx.ahk ترسل له PostMessage لإعادة التحميل فورًا.

التشغيل:  pythonw FlxGUI.py
"""

from collections import deque
import contextlib
import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time
import winreg
import xml.etree.ElementTree as ET

from PySide6.QtCore import (
    QEvent,
    QFileInfo,
    QLocale,
    QObject,
    QRect,
    QSettings,
    QSize,
    Qt,
    QThread,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QIcon,
    QKeySequence,
    QPainter,
    QPalette,
    QPen,
    QPixmap,
    QShortcut,
)
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFileIconProvider,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProxyStyle,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QStyle,
    QStyleOptionViewItem,
    QStyledItemDelegate,
    QSystemTrayIcon,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from flx_icons import ensure_qss_assets, render_brand_icon, svg_icon, svg_pixmap  # noqa: E402
from ini_manager import (  # noqa: E402
    FlxConfig,
    HotkeyEntry,
    _extract_ahk_script_target,
    backup_file,
    display_key,
    join_fullkey,
    split_ahk_action,
    split_fullkey,
    strip_modifiers,
)

# ------------------------------------------------------------------ المسارات

BASE_DIR = os.path.dirname(SCRIPTS_DIR)
INI_PATH = os.path.join(BASE_DIR, "Flx_Settings.ini")
THEME_PATH = os.path.join(SCRIPTS_DIR, "flx_theme.qss")
TE_TSV = os.path.join(SCRIPTS_DIR, "TextExpander.tsv")
TE_INI = os.path.join(SCRIPTS_DIR, "TextExpander.ini")
TE_SCRIPT = os.path.join(SCRIPTS_DIR, "TextExpander.ahk")

# محاذاة بصرية يمينية صريحة (AlignAbsolute يمنع Qt من عكس AlignRight تلقائيًا في وضع RTL)
ALIGN_RTL = (
    Qt.AlignmentFlag.AlignRight
    | Qt.AlignmentFlag.AlignAbsolute
    | Qt.AlignmentFlag.AlignVCenter
)


def _te_unescape(text):
    out = []
    i = 0
    mapping = {"n": "\n", "t": "\t", "\\": "\\"}
    while i < len(text):
        if text[i] == "\\" and i + 1 < len(text) and text[i + 1] in mapping:
            out.append(mapping[text[i + 1]])
            i += 2
            continue
        out.append(text[i])
        i += 1
    return "".join(out)


def _te_escape(text):
    return text.replace("\\", "\\\\").replace("\t", "\\t").replace("\r", "").replace("\n", "\\n")


def load_text_expander():
    entries = []
    if not os.path.exists(TE_TSV):
        return entries
    try:
        with open(TE_TSV, encoding="utf-8-sig", errors="replace") as f:
            for line in f:
                line = line.rstrip("\r\n")
                if not line.strip() or "\t" not in line:
                    continue
                abbrev, replacement = line.split("\t", 1)
                entries.append((abbrev, _te_unescape(replacement)))
    except OSError:
        pass
    return entries


def save_text_expander(entries):
    with open(TE_TSV, "w", encoding="utf-8-sig", newline="\r\n") as f:
        for abbrev, replacement in entries:
            f.write(f"{abbrev}\t{_te_escape(replacement)}\n")


def _read_text_auto(path):
    """قراءة ملف نصي/INI يدعم UTF-16 (مع BOM) و UTF-8 بسلاسة."""
    with open(path, "rb") as f:
        raw = f.read()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    return raw.decode("utf-8-sig", errors="replace")


def load_te_options():
    enabled, immediate = True, False
    if not os.path.exists(TE_INI):
        return enabled, immediate
    try:
        section = ""
        for line in _read_text_auto(TE_INI).splitlines():
            line = line.strip()
            if not line or line.startswith(";"):
                continue
            if line.startswith("[") and line.endswith("]"):
                section = line[1:-1].strip().lower()
                continue
            if section != "options" or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key, value = key.strip().lower(), value.strip().lower()
            if key == "enabled":
                enabled = value in ("1", "true", "yes", "on")
            elif key == "immediate":
                immediate = value in ("1", "true", "yes", "on")
    except OSError:
        pass
    return enabled, immediate


def save_te_options(enabled, immediate):
    # UTF-16 LE BOM هو الترميز الأصلي الذي يقرأه IniRead في ويندوز وAutoHotkey بدون أخطاء BOM
    with open(TE_INI, "w", encoding="utf-16", newline="\r\n") as f:
        f.write("[Options]\n")
        f.write(f"Enabled={1 if enabled else 0}\n")
        f.write(f"Immediate={1 if immediate else 0}\n")


def _ahk_install_dirs():
    dirs = []
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\AutoHotkey") as key:
            install_dir, _ = winreg.QueryValueEx(key, "InstallDir")
            if install_dir:
                dirs.append(install_dir.rstrip("\\"))
    except OSError:
        pass
    for folder in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
        if folder:
            cand = os.path.join(folder, "AutoHotkey")
            if cand not in dirs:
                dirs.append(cand)
    return dirs


def find_ahk_interpreter(prefer_uia: bool = True):
    names = (
        "AutoHotkeyU64_UIA.exe",
        "AutoHotkeyU32_UIA.exe",
        "AutoHotkeyU64.exe",
        "AutoHotkeyU32.exe",
        "AutoHotkey.exe",
    ) if prefer_uia else (
        "AutoHotkeyU64.exe",
        "AutoHotkeyU32.exe",
        "AutoHotkey.exe",
    )
    for d in _ahk_install_dirs():
        for exe in names:
            path = os.path.join(d, exe)
            if os.path.exists(path):
                return path
    return None


def find_ahk_uia_exe():
    for d in _ahk_install_dirs():
        for exe in ("AutoHotkeyU64_UIA.exe", "AutoHotkeyU32_UIA.exe"):
            path = os.path.join(d, exe)
            if os.path.exists(path):
                return path
    return None


def find_ahk_v2_exe():
    for d in _ahk_install_dirs():
        for rel in (
            os.path.join("v2", "AutoHotkey64.exe"),
            os.path.join("v2", "AutoHotkey32.exe"),
            os.path.join("v2", "AutoHotkey.exe"),
            os.path.join("UX", "AutoHotkeyUX.exe"),
        ):
            path = os.path.join(d, rel)
            if os.path.exists(path):
                return path
    return None


def is_hwnd_uiaccess(hwnd) -> bool:
    """يتحقق مما إذا كانت نافذة محرك AutoHotkey تعمل بصلاحية UI Access."""
    if not hwnd:
        return False
    pid = wintypes.DWORD(0)
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return False
    hproc = _kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not hproc:
        return False
    try:
        buf = ctypes.create_unicode_buffer(512)
        sz = wintypes.DWORD(512)
        if _kernel32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(sz)):
            if "_uia.exe" in buf.value.lower():
                return True
        htok = wintypes.HANDLE()
        if ctypes.windll.advapi32.OpenProcessToken(hproc, 0x0008, ctypes.byref(htok)):  # TOKEN_QUERY
            try:
                val = wintypes.DWORD(0)
                ret = wintypes.DWORD(0)
                if ctypes.windll.advapi32.GetTokenInformation(
                    htok, 26, ctypes.byref(val), ctypes.sizeof(val), ctypes.byref(ret)
                ):  # TokenUIAccess = 26
                    return bool(val.value)
            finally:
                _kernel32.CloseHandle(htok)
    except Exception:
        pass
    finally:
        _kernel32.CloseHandle(hproc)
    return False


# ------------------------------------------------------------------ IPC مع Flx.ahk

WM_APP = 0x8000
RELOAD_WPARAM = 0x464C58  # "FLX"
SUSPEND_WPARAM = 0x464C53  # "FLS"

_user32 = ctypes.windll.user32
_kernel32 = ctypes.windll.kernel32


def find_ahk_script_window(*keywords):
    """البحث عن نافذة AutoHotkey المخفية التي يطابق عنوانها أحد الأسماء المحددة."""
    needles = tuple(k.lower() for k in keywords if k)
    if not needles:
        return None
    result = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _lparam):
        buf = ctypes.create_unicode_buffer(256)
        _user32.GetClassNameW(hwnd, buf, 256)
        if buf.value != "AutoHotkey":
            return True
        title = ctypes.create_unicode_buffer(512)
        _user32.GetWindowTextW(hwnd, title, 512)
        t = title.value.lower()
        if any(n in t for n in needles):
            result.append(hwnd)
            return False
        return True

    _user32.EnumWindows(cb, 0)
    return result[0] if result else None


def find_flx_ahk_window():
    """البحث عن النافذة المخفية لـ Flx.ahk (كلاس AutoHotkey والعنوان يحوي اسم الملف)."""
    return find_ahk_script_window("flx.ahk", "flx.exe")


def find_text_expander_window():
    """التحقق السريع من تشغيل موسّع النصوص TextExpander.ahk في الخلفية."""
    return find_ahk_script_window("textexpander.ahk")


def post_reload():
    """إرسال رسالة إعادة التحميل إلى Flx.ahk. يعيد True إذا نجح الإرسال."""
    hwnd = find_flx_ahk_window()
    if not hwnd:
        return False
    return bool(_user32.PostMessageW(hwnd, WM_APP, RELOAD_WPARAM, 0))


def post_suspend(suspend: bool) -> bool:
    """تعطيل أو تفعيل اختصارات Flx.ahk مؤقتًا أثناء التقاط الاختصار في البحث."""
    hwnd = find_flx_ahk_window()
    if not hwnd:
        return False
    return bool(_user32.PostMessageW(hwnd, WM_APP, SUSPEND_WPARAM, 1 if suspend else 0))


_user32.GetAsyncKeyState.restype = ctypes.c_short
_user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
_user32.MapVirtualKeyW.restype = wintypes.UINT
_user32.SetWindowsHookExW.argtypes = [
    ctypes.c_int,
    ctypes.c_void_p,
    wintypes.HINSTANCE,
    wintypes.DWORD,
]
_user32.SetWindowsHookExW.restype = wintypes.HHOOK
_user32.CallNextHookEx.argtypes = [
    wintypes.HHOOK,
    ctypes.c_int,
    wintypes.WPARAM,
    wintypes.LPARAM,
]
_user32.CallNextHookEx.restype = ctypes.c_ssize_t
_user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
_user32.UnhookWindowsHookEx.restype = wintypes.BOOL

WH_KEYBOARD_LL = 13
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
LLKHF_EXTENDED = 0x01
HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


def is_key_pressed(vk):
    return bool(_user32.GetAsyncKeyState(vk) & 0x8000)


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


def get_cursor_pos():
    pt = POINT()
    _user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


def window_from_point(x, y):
    hwnd = _user32.WindowFromPoint(POINT(x, y))
    return hwnd or None


def get_root_window(hwnd):
    return _user32.GetAncestor(hwnd, 2) or hwnd  # GA_ROOT


def get_window_pid(hwnd):
    pid = wintypes.DWORD()
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def get_window_exe_path(hwnd):
    pid = get_window_pid(hwnd)
    if not pid:
        return ""
    process_query_limited = 0x1000
    handle = _kernel32.OpenProcess(process_query_limited, False, pid)
    if not handle:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(2048)
        size = wintypes.DWORD(2048)
        if _kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return buf.value
        return ""
    finally:
        _kernel32.CloseHandle(handle)


def get_window_exe(hwnd):
    path = get_window_exe_path(hwnd)
    return os.path.basename(path) if path else ""


# ------------------------------------------------------------------ خرائط المفاتيح

VK_NAMES = {
    0x08: "Backspace",
    0x09: "Tab",
    0x0D: "Enter",
    0x13: "Pause",
    0x14: "CapsLock",
    0x1B: "Esc",
    0x20: "Space",
    0x21: "PgUp",
    0x22: "PgDn",
    0x23: "End",
    0x24: "Home",
    0x25: "Left",
    0x26: "Up",
    0x27: "Right",
    0x28: "Down",
    0x2C: "PrintScreen",
    0x2D: "Insert",
    0x2E: "Delete",
    0x5D: "AppsKey",
    0x6A: "NumpadMult",
    0x6B: "NumpadAdd",
    0x6D: "NumpadSub",
    0x6E: "NumpadDot",
    0x6F: "NumpadDiv",
    0x90: "NumLock",
    0x91: "ScrollLock",
    0xBA: ";",
    0xBB: "=",
    0xBC: ",",
    0xBD: "-",
    0xBE: ".",
    0xBF: "/",
    0xC0: "`",
    0xDB: "[",
    0xDC: "\\",
    0xDD: "]",
    0xDE: "'",
    0xE2: "\\",
}

MODIFIER_VK_MAP = {
    0x11: "ctrl",
    0xA2: "ctrl",
    0xA3: "ctrl",
    0x10: "shift",
    0xA0: "shift",
    0xA1: "shift",
    0x12: "alt",
    0xA4: "alt",
    0xA5: "alt",
    0x5B: "win",
    0x5C: "win",
}

MOUSE_EXTRA_VKS = (0x04, 0x05, 0x06)

EXCLUDED_VKS = (
    set(range(0x01, 0x07))
    | set(range(0x0A, 0x10))
    | set(MODIFIER_VK_MAP)
    | {0x1B, 0xE7}
)

SC_HINTS = {
    "SC001": "Esc",
    "SC00E": "Backspace",
    "SC00F": "Tab",
    "SC01A": "[ / ج",
    "SC01B": "] / د",
    "SC01C": "Enter الرئيسي",
    "SC01D": "Ctrl الأيسر",
    "SC027": "; / ك",
    "SC028": "' / ط",
    "SC029": "` / ذ",
    "SC02A": "Shift الأيسر",
    "SC02B": "\\ (فوق Enter)",
    "SC033": ", / و",
    "SC034": ". / ز",
    "SC035": "سلاش (/ الرئيسي)",
    "SC036": "Shift الأيمن",
    "SC037": "NumpadMult *",
    "SC038": "Alt الأيسر",
    "SC039": "Space",
    "SC03A": "CapsLock",
    "SC045": "Pause",
    "SC046": "ScrollLock",
    "SC04A": "NumpadSub -",
    "SC04E": "NumpadAdd +",
    "SC053": "NumpadDot .",
    "SC056": "\\ الأيسر (ISO)",
    "SC11C": "NumpadEnter",
    "SC11D": "Ctrl الأيمن",
    "SC135": "NumpadDiv /",
    "SC137": "PrintScreen",
    "SC138": "Alt الأيمن",
    "SC145": "NumLock",
    "SC147": "Home",
    "SC148": "Up",
    "SC149": "PgUp",
    "SC14B": "Left",
    "SC14D": "Right",
    "SC14F": "End",
    "SC150": "Down",
    "SC151": "PgDn",
    "SC152": "Insert",
    "SC153": "Delete",
    "SC15B": "Win الأيسر",
    "SC15C": "Win الأيمن",
    "SC15D": "AppsKey",
    "VK04": "زر الماوس الأوسط",
    "VK05": "زر الماوس الجانبي 1",
    "VK06": "زر الماوس الجانبي 2",
}


def vk_to_name(vk):
    if vk in VK_NAMES:
        return VK_NAMES[vk]
    if 0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A:
        return chr(vk)
    if 0x60 <= vk <= 0x69:
        return f"Numpad{vk - 0x60}"
    if 0x70 <= vk <= 0x87:
        return f"F{vk - 0x6F}"
    return f"VK{vk:02X}"


def event_to_physical_code(vk: int, scan_code: int = 0, extended: bool = False) -> str:
    """يحوّل حدث ضغط الزر إلى رمز AHK الفيزيائي الدقيق (SCxxx أو VKxx للماوس)."""
    if vk in MOUSE_EXTRA_VKS:
        return f"VK{vk:02X}"
    if scan_code > 0:
        sc_num = (0x100 if extended else 0) + (scan_code & 0xFF)
        if 0 < sc_num <= 0x1FF:
            return f"SC{sc_num:03X}"
    if vk == 0x13:
        return "Pause"
    return f"VK{vk:02X}"


def vk_to_physical_code(vk: int) -> str:
    """بديل استعلامي يحوّل VK إلى SCxxx عبر MapVirtualKeyW عند عدم توفر الخطاف."""
    if vk in MOUSE_EXTRA_VKS:
        return f"VK{vk:02X}"
    vsc_ex = _user32.MapVirtualKeyW(vk, 4)  # MAPVK_VK_TO_VSC_EX
    if vsc_ex:
        hi = (vsc_ex >> 8) & 0xFF
        lo = vsc_ex & 0xFF
        if lo:
            sc_num = (0x100 | lo) if hi in (0xE0, 0xE1) else lo
            return f"SC{sc_num:03X}"
    return f"VK{vk:02X}"


def describe_physical_key(code: str, vk: int = 0) -> str:
    """وصف بشري واضح يوضح الزر الدقيق الملتقط للمستخدم."""
    up = code.upper()
    if up in SC_HINTS:
        return SC_HINTS[up]
    if vk:
        return vk_to_name(vk)
    return code


_MOUSE_SEND_NAMES = {0x04: "MButton", 0x05: "XButton1", 0x06: "XButton2"}


def vk_to_ahk_send_token(vk: int, scan_code: int = 0, extended: bool = False) -> tuple[str, str]:
    """يحوّل VK إلى الحرف أو اسم المفتاح المباشر لصيغة AHK Send بدل رمز SCxxx."""
    if vk in _MOUSE_SEND_NAMES:
        name = _MOUSE_SEND_NAMES[vk]
        return f"{{{name}}}", name
    if vk == 0x0D and extended:
        return "{NumpadEnter}", "NumpadEnter"
    if 0x41 <= vk <= 0x5A:
        ch = chr(vk).lower()
        return ch, chr(vk)
    if 0x30 <= vk <= 0x39:
        ch = chr(vk)
        return ch, ch
    name = vk_to_name(vk)
    if len(name) == 1:
        token = f"{{{name}}}" if name in "+^!#{}" else name
        return token, name
    if name.startswith("VK"):
        mapped = _user32.MapVirtualKeyW(vk, 2) & 0xFFFF
        if 0x21 <= mapped <= 0x7E:
            ch = chr(mapped).lower()
            token = f"{{{ch}}}" if ch in "+^!#{}" else ch
            return token, ch
        return f"{{{name}}}", name
    return f"{{{name}}}", name


def format_ahk_send_chord(
    token: str,
    ctrl: bool = False,
    shift: bool = False,
    alt: bool = False,
    win: bool = False,
) -> str:
    """يبني تركيبة Send القياسية مثل ^c أو !{Tab} أو /."""
    prefix = (
        ("^" if ctrl else "")
        + ("+" if shift else "")
        + ("!" if alt else "")
        + ("#" if win else "")
    )
    return prefix + token


def normalize_base_code(raw: str) -> str:
    """تطبيع رمز زر Flx الأساسي للمقارنة (SC056 / VKxx)."""
    cleaned = strip_modifiers((raw or "").strip()).upper()
    if re.fullmatch(r"SC[0-9A-F]{1,3}", cleaned):
        return f"SC{int(cleaned[2:], 16):03X}"
    if re.fullmatch(r"VK[0-9A-F]{1,2}", cleaned):
        return f"VK{int(cleaned[2:], 16):02X}"
    return cleaned


# ------------------------------------------------------------------ أدوات واجهة ومكونات مخصّصة


class FlxCleanStyle(QProxyStyle):
    """يزيل إطار التركيز المنقط الافتراضي في ويندوز مع الحفاظ على التركيز عبر QSS."""

    def drawPrimitive(self, element, option, painter, widget=None):
        if element == QStyle.PrimitiveElement.PE_FrameFocusRect:
            return
        super().drawPrimitive(element, option, painter, widget)


def apply_dark_titlebar(widget: QWidget) -> None:
    """تطبيق شريط العنوان الداكن والزوايا الدائرية (Windows 11 DWM) ليتماهى مع خلفية Studio #0F1219."""
    if sys.platform != "win32" or widget is None:
        return
    if widget.testAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen):
        return
    try:
        hwnd = wintypes.HWND(int(widget.winId()))
        dwm = ctypes.windll.dwmapi
        dark = ctypes.c_int(1)
        dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark), ctypes.sizeof(dark))
        # BGR: #0F1219 -> 0x0019120F, #F8FAFC -> 0x00FCFAF8, #23293A -> 0x003A2923
        caption_bgr = ctypes.c_int(0x0019120F)
        text_bgr = ctypes.c_int(0x00FCFAF8)
        border_bgr = ctypes.c_int(0x003A2923)
        corner_round = ctypes.c_int(2)
        dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(caption_bgr), ctypes.sizeof(caption_bgr))
        dwm.DwmSetWindowAttribute(hwnd, 36, ctypes.byref(text_bgr), ctypes.sizeof(text_bgr))
        dwm.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(border_bgr), ctypes.sizeof(border_bgr))
        dwm.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(corner_round), ctypes.sizeof(corner_round))
    except Exception:
        pass


def load_stylesheet(app):
    """يقرأ الثيم ويزرع مسارات مؤشرات SVG عالية الدقة في QSS."""
    if not os.path.exists(THEME_PATH):
        return
    try:
        with open(THEME_PATH, encoding="utf-8") as f:
            qss = f.read()
        assets = ensure_qss_assets()
        for key, path in assets.items():
            qss = qss.replace(f"@{key}@", path)
        app.setStyleSheet(qss)
    except OSError:
        pass


def make_button(
    text,
    icon_name=None,
    obj_name=None,
    icon_color="#b4bccf",
    icon_size=16,
    tooltip="",
):
    """ينشئ زرًا متناسق الارتفاع بأيقونة SVG واضحة وتباعد بصري مريح."""
    label = (" " + text) if (icon_name and text) else text
    btn = QPushButton(label)
    if obj_name:
        btn.setObjectName(obj_name)
    if icon_name:
        btn.setIcon(svg_icon(icon_name, icon_color, icon_size))
        btn.setIconSize(QSize(icon_size, icon_size))
    if tooltip:
        btn.setToolTip(tooltip)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    return btn


def make_search_field(placeholder="بحث…  (Ctrl+F)"):
    """حقل بحث موحّد بأيقونة عدسة SVG مضمّنة."""
    edit = QLineEdit()
    edit.setObjectName("SearchField")
    edit.setPlaceholderText(placeholder)
    edit.setClearButtonEnabled(True)
    edit.addAction(
        svg_icon("search", "#7a8399", 15),
        QLineEdit.ActionPosition.LeadingPosition,
    )
    return edit


def make_field_label(text):
    lbl = QLabel(text)
    lbl.setObjectName("FieldLabel")
    return lbl


def format_shortcut_preview(flx, ctrl, shift, alt, win, key_text):
    """يكوّن معاينة مقروءة للتركيبة مثل Flx + Ctrl + T."""
    parts = []
    if flx:
        parts.append("Flx")
    if ctrl:
        parts.append("Ctrl")
    if shift:
        parts.append("Shift")
    if alt:
        parts.append("Alt")
    if win:
        parts.append("Win")
    raw = (key_text or "").strip()
    parts.append(raw if raw else "...")
    return " + ".join(parts)


class ShortcutPreviewBar(QFrame):
    """معاينة بصرية حيّة لأزرار الاختصار على هيئة مفاتيح بارزة مع شرح الزر الفيزيائي."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("PreviewBar")
        self.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self._text = "Flx + ..."
        self._lay = QHBoxLayout(self)
        self._lay.setContentsMargins(8, 4, 8, 4)
        self._lay.setSpacing(5)
        self.set_combo(True, False, False, False, False, "")

    def text(self) -> str:
        return self._text

    def _clear_items(self) -> None:
        while self._lay.count():
            item = self._lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _add_keycap(self, label: str, role: str = "", empty: bool = False) -> None:
        cap = QLabel(label)
        cap.setObjectName("PreviewKeycap")
        if role:
            cap.setProperty("role", role)
        if empty:
            cap.setProperty("empty", "true")
        cap.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._lay.addWidget(cap)

    def set_combo(
        self,
        flx: bool,
        ctrl: bool,
        shift: bool,
        alt: bool,
        win: bool,
        key_text: str,
    ) -> None:
        self._text = format_shortcut_preview(flx, ctrl, shift, alt, win, key_text)
        self._clear_items()
        mods = [
            (name, role)
            for enabled, name, role in (
                (flx, "Flx", "flx"),
                (ctrl, "Ctrl", ""),
                (shift, "Shift", ""),
                (alt, "Alt", ""),
                (win, "Win", ""),
            )
            if enabled
        ]
        for idx, (name, role) in enumerate(mods):
            if idx > 0:
                plus = QLabel("+")
                plus.setObjectName("PreviewPlus")
                self._lay.addWidget(plus)
            self._add_keycap(name, role=role)

        raw = (key_text or "").strip()
        if mods:
            plus = QLabel("+")
            plus.setObjectName("PreviewPlus")
            self._lay.addWidget(plus)
        if raw:
            self._add_keycap(raw, role="main")
            hint = describe_physical_key(raw.upper())
            if hint and hint.upper() != raw.upper() and (
                raw.upper().startswith(("SC", "VK"))
            ):
                desc = QLabel(f"· {hint}")
                desc.setObjectName("PreviewDescHint")
                self._lay.addWidget(desc)
        else:
            self._add_keycap("اختر مفتاحًا", empty=True)
        self.setToolTip(self._text)


class ModChipButton(QPushButton):
    """زر رقاقة للمعدّل قابل للنقر بالكامل من أول مرة بدون أي مستطيل تركيز منقط."""

    def __init__(self, name: str, parent=None):
        super().__init__(parent)
        self._name = name
        self.setObjectName("ModChip")
        self.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(11, 5, 11, 5)
        lay.setSpacing(7)

        self._box = QLabel()
        self._box.setObjectName("ModChipBox")
        self._box.setFixedSize(15, 15)
        self._box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._box.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        self._lbl = QLabel(name)
        self._lbl.setObjectName("ModChipText")
        self._lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        lay.addWidget(self._box)
        lay.addWidget(self._lbl)
        self.toggled.connect(self._sync_box)
        self._sync_box(False)

    def sizeHint(self) -> QSize:
        lay = self.layout()
        if lay is not None:
            return lay.sizeHint().expandedTo(QSize(74, 32))
        return super().sizeHint()

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def text(self) -> str:
        return self._name

    def _sync_box(self, checked: bool) -> None:
        if checked:
            self._box.setPixmap(svg_pixmap("check", "#0f1219", 11, scale=2, stroke_width=2.6))
        else:
            self._box.clear()
        for w in (self._box, self._lbl):
            w.setProperty("active", bool(checked))
            style = w.style()
            style.unpolish(w)
            style.polish(w)


def make_modifier_bar(on_change=None):
    """شريط رقاقات المعدّلات المشترك بين صفحتي الإضافة والتعديل."""
    lay = QHBoxLayout()
    lay.setContentsMargins(0, 2, 0, 2)
    lay.setSpacing(8)
    checks = []
    for name in ("Flx", "Ctrl", "Shift", "Alt", "Win"):
        chk = ModChipButton(name)
        if on_change is not None:
            chk.toggled.connect(on_change)
        lay.addWidget(chk)
        checks.append(chk)
    lay.addStretch()
    return lay, checks


class AdaptiveStackedWidget(QStackedWidget):
    """QStackedWidget يتكيّف ارتفاعه مع الصفحة المعروضة فقط (يمنع الفراغ العمودي)."""

    def sizeHint(self):
        w = self.currentWidget()
        return w.sizeHint() if w is not None else super().sizeHint()

    def minimumSizeHint(self):
        w = self.currentWidget()
        return w.minimumSizeHint() if w is not None else super().minimumSizeHint()

    def addWidget(self, w):
        idx = super().addWidget(w)
        self._sync_policies(self.currentIndex())
        return idx

    def setCurrentIndex(self, index):
        super().setCurrentIndex(index)
        self._sync_policies(index)
        self.updateGeometry()
        if self.parentWidget() is not None:
            self.parentWidget().updateGeometry()

    def _sync_policies(self, active_idx):
        for i in range(self.count()):
            w = self.widget(i)
            if w is None:
                continue
            v_pol = (
                QSizePolicy.Policy.Preferred
                if i == active_idx
                else QSizePolicy.Policy.Ignored
            )
            w.setSizePolicy(QSizePolicy.Policy.Expanding, v_pol)
            w.updateGeometry()

    def sizeHint(self):
        cur = self.currentWidget()
        return cur.sizeHint() if cur is not None else super().sizeHint()

    def minimumSizeHint(self):
        cur = self.currentWidget()
        return cur.minimumSizeHint() if cur is not None else super().minimumSizeHint()


class PanelCard(QFrame):
    """بطاقة تنظيمية بأسلوب Cursor Studio لتجميع الحقول بحدود رفيعة وتباين واضح."""

    def __init__(self, title=None, icon_name=None, header_trailing=None, accent="#38bdf8"):
        super().__init__()
        self.setObjectName("PanelCard")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(18, 15, 18, 15)
        self.body.setSpacing(12)
        if title:
            hdr = QHBoxLayout()
            hdr.setSpacing(9)
            if icon_name:
                ic = QLabel()
                ic.setPixmap(svg_pixmap(icon_name, accent, 17))
                ic.setFixedSize(20, 20)
                ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
                hdr.addWidget(ic)
            lbl = QLabel(title)
            lbl.setObjectName("CardTitle")
            lbl.setAlignment(ALIGN_RTL)
            hdr.addWidget(lbl)
            hdr.addStretch()
            if header_trailing is not None:
                hdr.addWidget(header_trailing)
            self.body.addLayout(hdr)


def build_page_header(title_text, subtitle_text, icon_name, trailing_widget=None):
    """رأس صفحة موحّد بأسلوب Flx Studio يجمع الأيقونة المتوهجة والعنوان والوصف."""
    wrap = QWidget()
    row = QHBoxLayout(wrap)
    row.setContentsMargins(0, 0, 0, 4)
    row.setSpacing(14)

    badge = QLabel()
    badge.setObjectName("HeaderIconBadge")
    badge.setFixedSize(42, 42)
    badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
    badge.setPixmap(svg_pixmap(icon_name, "#38bdf8", 20))
    row.addWidget(badge)

    col = QVBoxLayout()
    col.setContentsMargins(0, 0, 0, 0)
    col.setSpacing(2)
    title = QLabel(title_text)
    title.setObjectName("PageTitle")
    title.setAlignment(ALIGN_RTL)
    subtitle = QLabel(subtitle_text)
    subtitle.setObjectName("Subtitle")
    subtitle.setAlignment(ALIGN_RTL)
    subtitle.setWordWrap(True)
    col.addWidget(title)
    col.addWidget(subtitle)
    row.addLayout(col, 1)

    if trailing_widget is not None:
        row.addWidget(trailing_widget)
    return wrap


def wrap_scroll_page(content_widget):
    """يغلف صفحات النماذج بمساحة تمرير سلسة بلا حواف مزعجة."""
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.viewport().setObjectName("ScrollViewport")
    content_widget.setObjectName("PageBody")
    scroll.setWidget(content_widget)
    return scroll


def build_pinned_scroll_layout(page_widget, primary_widgets, trailing_widgets=()):
    """ينشئ تخطيط صفحة قابلًا للتمرير مع شريط أزرار رئيسي ثابت بالأسفل."""
    root = QVBoxLayout(page_widget)
    root.setContentsMargins(0, 0, 0, 0)
    root.setSpacing(0)

    body = QWidget()
    body_lay = QVBoxLayout(body)
    body_lay.setContentsMargins(24, 20, 24, 16)
    body_lay.setSpacing(13)
    scroll = wrap_scroll_page(body)
    root.addWidget(scroll, 1)

    footer = QFrame()
    footer.setObjectName("ActionFooter")
    fl = QHBoxLayout(footer)
    fl.setContentsMargins(24, 11, 24, 11)
    fl.setSpacing(10)
    for w in primary_widgets:
        fl.addWidget(w)
    fl.addStretch()
    for w in trailing_widgets:
        fl.addWidget(w)
    root.addWidget(footer)
    return body_lay


def vline():
    line = QFrame()
    line.setObjectName("StripDivider")
    line.setFrameShape(QFrame.Shape.VLine)
    line.setFixedHeight(42)
    return line


_STUDIO_ACCENT_HEX = {
    "sky": "#38bdf8",
    "pink": "#ec4899",
    "cobalt": "#58a6ff",
    "amber": "#f59e0b",
    "emerald": "#22c55e",
    "rose": "#f43f5e",
    "purple": "#a855f7",
}


class StatCard(QFrame):
    """بطاقة مؤشر إحصائي تفاعلية مستقلة بأسلوب Cursor Studio."""

    def __init__(
        self,
        label,
        icon_name="layers",
        value="--",
        mono=False,
        accent="sky",
        on_click=None,
        tooltip="",
    ):
        super().__init__()
        self._icon_name = icon_name
        self._on_click = on_click
        self.setObjectName("StatCardFrame")
        self.setProperty("accent", accent)
        if on_click is not None:
            self.setProperty("clickable", "true")
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        if tooltip:
            self.setToolTip(tooltip)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(13, 11, 13, 11)
        outer.setSpacing(11)

        self._ic_wrap = QLabel()
        self._ic_wrap.setObjectName("StatIconWrap")
        self._ic_wrap.setProperty("accent", accent)
        self._ic_wrap.setFixedSize(36, 36)
        self._ic_wrap.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._ic_wrap.setPixmap(svg_pixmap(icon_name, _STUDIO_ACCENT_HEX.get(accent, "#38bdf8"), 17))
        outer.addWidget(self._ic_wrap)

        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(1)
        self.value_label = QLabel(value)
        self.value_label.setObjectName("StatValueMono" if mono else "StatValue")
        self.value_label.setAlignment(ALIGN_RTL)
        self.text_label = QLabel(label)
        self.text_label.setObjectName("StatLabel")
        self.text_label.setAlignment(ALIGN_RTL)
        col.addWidget(self.value_label)
        col.addWidget(self.text_label)
        outer.addLayout(col, 1)

    def set_accent(self, accent: str):
        self.setProperty("accent", accent)
        self._ic_wrap.setProperty("accent", accent)
        self._ic_wrap.setPixmap(svg_pixmap(self._icon_name, _STUDIO_ACCENT_HEX.get(accent, "#38bdf8"), 17))
        for w in (self, self._ic_wrap):
            st = w.style()
            st.unpolish(w)
            st.polish(w)

    def set_value(self, value):
        self.value_label.setText(str(value))

    def set_value_object_name(self, name):
        """تبديل هوية التنسيق (مثل تلوين حالة وضع التسريع) مع إعادة التلوين."""
        self.value_label.setObjectName(name)
        style = self.value_label.style()
        style.unpolish(self.value_label)
        style.polish(self.value_label)

    def mousePressEvent(self, event):
        if self._on_click is not None and event.button() == Qt.MouseButton.LeftButton:
            self._on_click()
            event.accept()
            return
        super().mousePressEvent(event)


# ------------------------------------------------------------------ حوار اكتشاف المفتاح


@dataclass
class DetectedShortcut:
    key: str
    label: str
    ctrl: bool = False
    shift: bool = False
    alt: bool = False
    win: bool = False
    flx: bool = True


class KeyDetectDialog(QDialog):
    """حوار التقاط احترافي يقرأ الرمز الفيزيائي الدقيق (SCxxx) ويدعم الاختصارات الكاملة."""

    TIMEOUT_MS = 15000
    TICK_MS = 15

    def __init__(
        self,
        parent=None,
        capture_chord: bool = True,
        allow_mouse: bool = True,
        initial_flx: bool = True,
        base_key: str = "SC056",
        on_mods_live=None,
        output_mode: str = "scancode",
    ):
        super().__init__(parent)
        self.output_mode = output_mode
        is_send_mode = output_mode == "send_keys"
        if is_send_mode:
            title = "التقاط أزرار الإرسال"
        elif capture_chord:
            title = "اكتشاف الاختصار"
        else:
            title = "اكتشاف المفتاح الفيزيائي"
        self.setWindowTitle(title)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setModal(True)
        self.setFixedWidth(450)

        self.capture_chord = capture_chord
        self.allow_mouse = allow_mouse
        self._base_code = "" if is_send_mode else normalize_base_code(base_key)
        self._on_mods_live = on_mods_live

        self.detected = None
        self.detected_result = None

        self._elapsed = 0
        self._started = False
        self._hook = None
        self._hook_cb = None
        self._hook_queue = deque()
        self._pre_held_vks = set()
        self._fallback_prev_vks = set()
        self._mouse_prev_down = set()

        self._manual_flx = False if is_send_mode else bool(initial_flx)
        self._phys_flx = False
        self._held_mods = {
            "flx": self._manual_flx,
            "ctrl": False,
            "shift": False,
            "alt": False,
            "win": False,
        }
        self._latched_key = None
        self._latched_desc = ""
        self._latched_vk = 0
        self._latched_sc = ""
        self._latched_mods = dict(self._held_mods)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 18)
        lay.setSpacing(12)

        card = QFrame()
        card.setObjectName("HeroCard")
        cl = QHBoxLayout(card)
        cl.setContentsMargins(16, 15, 16, 15)
        cl.setSpacing(14)
        ic = QLabel()
        ic.setObjectName("HeaderIconBadge")
        ic.setFixedSize(46, 46)
        ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ic.setPixmap(svg_pixmap("detect", "#38bdf8", 22))
        cl.addWidget(ic)

        tcol = QVBoxLayout()
        tcol.setSpacing(4)
        if is_send_mode:
            h_txt = "اضغط الزر أو الاختصار المطلوب إرساله ثم أفلت…"
            s_txt = "يكتب الحرف أو اسم المفتاح المباشر بصيغة Send (مثل c أو ^c أو !{Tab} أو /) بدل الرمز الفيزيائي"
        elif capture_chord:
            h_txt = "اضغط الاختصار المطلوب ثم أفلت…"
            s_txt = "يدعم التقاط المعدّلات تلقائيًا (Ctrl + Shift + الزر) ويميز كل زر برمزه الدقيق (SC)"
        else:
            h_txt = "اضغط المفتاح الفيزيائي المطلوب ثم أفلت…"
            s_txt = "يلتقط الرمز الفيزيائي الدقيق للزر (مثل SC056) لتمييزه عن أي زر مشابه"
        headline = QLabel(h_txt)
        headline.setObjectName("CardTitle")
        headline.setAlignment(ALIGN_RTL)
        sub = QLabel(s_txt)
        sub.setProperty("role", "hint")
        sub.setAlignment(ALIGN_RTL)
        sub.setWordWrap(True)
        tcol.addWidget(headline)
        tcol.addWidget(sub)
        cl.addLayout(tcol, 1)
        lay.addWidget(card)

        self.mod_pills = {}
        if capture_chord:
            mod_row = QHBoxLayout()
            mod_row.setSpacing(8)
            mod_items = (
                (("ctrl", "Ctrl"), ("shift", "Shift"), ("alt", "Alt"), ("win", "Win"))
                if is_send_mode
                else (("flx", "Flx"), ("ctrl", "Ctrl"), ("shift", "Shift"), ("alt", "Alt"), ("win", "Win"))
            )
            for mod_key, mod_label in mod_items:
                pill = QPushButton(mod_label)
                pill.setObjectName("DetectModBadge")
                pill.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                if mod_key == "flx":
                    pill.setCursor(Qt.CursorShape.PointingHandCursor)
                    pill.setToolTip("اضغط لتبديل تضمين زر Flx أثناء الاكتشاف")
                    pill.clicked.connect(self._toggle_manual_flx)
                else:
                    pill.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
                self.mod_pills[mod_key] = pill
                mod_row.addWidget(pill, 1)
            lay.addLayout(mod_row)

        self.key_badge = QLabel("في انتظار الضغط…")
        self.key_badge.setObjectName("DetectKeyBadge")
        self.key_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.key_badge)

        foot = QHBoxLayout()
        foot.setSpacing(10)
        self.countdown_lbl = QLabel("ينتهي بعد 15 ثانية — الإفلات يعتمد الاختصار مباشرة")
        self.countdown_lbl.setProperty("role", "hint")
        self.countdown_lbl.setAlignment(ALIGN_RTL)
        foot.addWidget(self.countdown_lbl, 1)
        cancel_btn = make_button("إلغاء", "reset", obj_name="GhostButton")
        cancel_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        cancel_btn.clicked.connect(self.reject)
        foot.addWidget(cancel_btn)
        lay.addLayout(foot)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._poll)
        self._refresh_display()

    def _flx_active(self) -> bool:
        return self._manual_flx or self._phys_flx

    def _toggle_manual_flx(self) -> None:
        self._manual_flx = not self._manual_flx
        self._held_mods["flx"] = self._flx_active()
        if self._latched_key is not None:
            self._latched_mods["flx"] = self._flx_active()
        self._refresh_display()

    def _set_pill_active(self, pill: QPushButton, active: bool) -> None:
        val = "true" if active else "false"
        if pill.property("active") != val:
            pill.setProperty("active", val)
            style = pill.style()
            style.unpolish(pill)
            style.polish(pill)

    def _refresh_display(self) -> None:
        mods = self._latched_mods if self._latched_key is not None else self._held_mods
        if self.capture_chord:
            for mod_key, pill in self.mod_pills.items():
                self._set_pill_active(pill, bool(mods.get(mod_key, False)))
            if self._on_mods_live is not None:
                self._on_mods_live(
                    bool(mods.get("flx", False)),
                    bool(mods.get("ctrl", False)),
                    bool(mods.get("shift", False)),
                    bool(mods.get("alt", False)),
                    bool(mods.get("win", False)),
                )
        if self._latched_key is not None:
            parts = []
            if self.capture_chord:
                for k, name in (
                    ("flx", "Flx"),
                    ("ctrl", "Ctrl"),
                    ("shift", "Shift"),
                    ("alt", "Alt"),
                    ("win", "Win"),
                ):
                    if mods.get(k):
                        parts.append(name)
            parts.append(self._latched_key)
            combo_txt = " + ".join(parts)
            desc = f"  ({self._latched_desc})" if self._latched_desc else ""
            self.key_badge.setText(f"{combo_txt}{desc}")
        else:
            self.key_badge.setText("في انتظار الضغط…")

    def _install_hook(self) -> None:
        if self._hook is not None or self.testAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen):
            return

        def low_level_proc(n_code, w_param, l_param):
            if n_code >= 0 and l_param:
                kb = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                vk = int(kb.vkCode)
                scan_code = int(kb.scanCode)
                extended = bool(kb.flags & LLKHF_EXTENDED)
                if w_param in (WM_KEYDOWN, WM_SYSKEYDOWN):
                    self._hook_queue.append((True, vk, scan_code, extended))
                    if self.isVisible() and vk not in self._pre_held_vks and vk != 0xE7:
                        if not (self.capture_chord and vk in MODIFIER_VK_MAP):
                            return 1
                elif w_param in (WM_KEYUP, WM_SYSKEYUP):
                    self._hook_queue.append((False, vk, scan_code, extended))
            return _user32.CallNextHookEx(self._hook, n_code, w_param, l_param)

        self._hook_cb = HOOKPROC(low_level_proc)
        self._hook = _user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._hook_cb, 0, 0) or None

    def _stop_capture(self) -> None:
        if self.timer.isActive():
            self.timer.stop()
        if self._hook is not None:
            with contextlib.suppress(OSError, ctypes.ArgumentError):
                _user32.UnhookWindowsHookEx(self._hook)
            self._hook = None
        self._hook_cb = None

    def _start_capture(self) -> None:
        if self._started:
            return
        self._started = True
        self._pre_held_vks = {
            vk for vk in range(0x04, 0xFE) if vk not in MODIFIER_VK_MAP and is_key_pressed(vk)
        }
        self._mouse_prev_down = {vk for vk in MOUSE_EXTRA_VKS if is_key_pressed(vk)}
        self._fallback_prev_vks = set(self._pre_held_vks)
        self._install_hook()
        self.timer.start(self.TICK_MS)

    def _sync_modifier_release(self, mod_name: str) -> None:
        pairs = {
            "ctrl": (0xA2, 0xA3, 0x11),
            "shift": (0xA0, 0xA1, 0x10),
            "alt": (0xA4, 0xA5, 0x12),
            "win": (0x5B, 0x5C),
        }
        self._held_mods[mod_name] = any(is_key_pressed(v) for v in pairs.get(mod_name, ()))

    def _accept_latched(self) -> None:
        if self._latched_key is None:
            return
        mods = self._latched_mods
        if self.output_mode == "send_keys":
            self.detected = format_ahk_send_chord(
                self._latched_key,
                ctrl=bool(mods.get("ctrl")),
                shift=bool(mods.get("shift")),
                alt=bool(mods.get("alt")),
                win=bool(mods.get("win")),
            )
            flx_flag = False
        else:
            self.detected = self._latched_key
            flx_flag = bool(mods.get("flx"))
        self.detected_result = DetectedShortcut(
            key=self.detected,
            label=self._latched_desc,
            ctrl=bool(mods.get("ctrl")),
            shift=bool(mods.get("shift")),
            alt=bool(mods.get("alt")),
            win=bool(mods.get("win")),
            flx=flx_flag,
        )
        self._stop_capture()
        self.accept()

    def _process_key_event(
        self, is_down: bool, vk: int, scan_code: int = 0, extended: bool = False
    ) -> None:
        if vk == 0xE7 or vk in (0x01, 0x02):
            return
        code = event_to_physical_code(vk, scan_code, extended)
        if is_down:
            if vk in self._pre_held_vks:
                return
            self._elapsed = 0
            if self.capture_chord:
                if vk in MODIFIER_VK_MAP:
                    m = MODIFIER_VK_MAP[vk]
                    self._held_mods[m] = True
                    if self._latched_key is not None:
                        self._latched_mods[m] = True
                    self._refresh_display()
                    return
                if self._base_code and code.upper() == self._base_code:
                    self._phys_flx = True
                    self._held_mods["flx"] = self._flx_active()
                    if self._latched_key is not None:
                        self._latched_mods["flx"] = self._flx_active()
                    self._refresh_display()
                    return
            if self._latched_key is None:
                if self.output_mode == "send_keys":
                    token, label = vk_to_ahk_send_token(vk, scan_code, extended)
                    self._latched_key = token
                    self._latched_desc = label
                else:
                    self._latched_key = code
                    self._latched_desc = describe_physical_key(code, vk)
                self._latched_vk = vk
                self._latched_sc = code
                self._latched_mods = {
                    **self._held_mods,
                    "flx": False if self.output_mode == "send_keys" else self._flx_active(),
                }
            else:
                for m in ("ctrl", "shift", "alt", "win"):
                    if self._held_mods[m]:
                        self._latched_mods[m] = True
                if self._flx_active():
                    self._latched_mods["flx"] = True
            self._refresh_display()
            return

        # تحرير المفتاح
        if vk in self._pre_held_vks:
            self._pre_held_vks.discard(vk)
            return
        if self._latched_key is not None and (vk == self._latched_vk or code == self._latched_sc):
            self._accept_latched()
            return
        if self.capture_chord:
            if vk in MODIFIER_VK_MAP:
                self._sync_modifier_release(MODIFIER_VK_MAP[vk])
                self._refresh_display()
                return
            if self._base_code and code.upper() == self._base_code:
                self._phys_flx = False
                self._held_mods["flx"] = self._flx_active()
                self._refresh_display()

    def _poll(self) -> None:
        while self._hook_queue:
            is_down, vk, sc, ext = self._hook_queue.popleft()
            self._process_key_event(is_down, vk, sc, ext)
            if not self._hook_cb and self.detected_result is not None:
                return

        if self._pre_held_vks:
            for vk in list(self._pre_held_vks):
                if not is_key_pressed(vk):
                    self._pre_held_vks.discard(vk)

        # التزامن الاحتياطي للمعدّلات + أزرار الماوس الإضافية (XButton1/2, MButton)
        if self.capture_chord and self._latched_key is None:
            changed = False
            for m, vks in (
                ("ctrl", (0xA2, 0xA3, 0x11)),
                ("shift", (0xA0, 0xA1, 0x10)),
                ("alt", (0xA4, 0xA5, 0x12)),
                ("win", (0x5B, 0x5C)),
            ):
                now = any(is_key_pressed(v) for v in vks)
                if now != self._held_mods[m]:
                    self._held_mods[m] = now
                    changed = True
            if changed:
                self._refresh_display()

        if self.allow_mouse:
            for mvk in MOUSE_EXTRA_VKS:
                down = is_key_pressed(mvk)
                was = mvk in self._mouse_prev_down
                if down and not was:
                    self._mouse_prev_down.add(mvk)
                    self._process_key_event(True, mvk, 0, False)
                elif not down and was:
                    self._mouse_prev_down.discard(mvk)
                    self._process_key_event(False, mvk, 0, False)
                    if self.detected_result is not None:
                        return

        # بديل في حال تعذّر تثبيت خطاف لوحة المفاتيح
        if self._hook is None and not self.testAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen):
            for vk in range(0x07, 0xFE):
                if vk == 0xE7 or (self.capture_chord and vk in MODIFIER_VK_MAP):
                    continue
                if vk in range(0x0A, 0x10):
                    continue
                down = is_key_pressed(vk)
                was = vk in self._fallback_prev_vks
                if down and not was:
                    self._fallback_prev_vks.add(vk)
                    sc = vk_to_physical_code(vk)
                    sc_num = int(sc[2:], 16) if sc.startswith("SC") else 0
                    self._process_key_event(True, vk, sc_num & 0xFF, sc_num >= 0x100)
                elif not down and was:
                    self._fallback_prev_vks.discard(vk)
                    if self._latched_vk == vk:
                        self._accept_latched()
                        return

        self._elapsed += self.TICK_MS
        if self._elapsed % 1000 < self.TICK_MS:
            rem = max(0, (self.TIMEOUT_MS - self._elapsed) // 1000)
            self.countdown_lbl.setText(
                f"ينتهي بعد {rem} ثانية — الإفلات يعتمد الاختصار مباشرة"
            )
        if self._elapsed >= self.TIMEOUT_MS:
            self._stop_capture()
            self.reject()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._start_capture()

    def keyPressEvent(self, event) -> None:
        # منع Esc أو Enter أو Space من إغلاق الحوار افتراضيًا حتى يتسنى التقاطها كمفاتيح حقيقية
        event.accept()

    def closeEvent(self, event) -> None:
        self._stop_capture()
        super().closeEvent(event)

    def done(self, result: int) -> None:
        self._stop_capture()
        super().done(result)

    @staticmethod
    def detect(
        parent=None,
        capture_chord: bool = False,
        allow_mouse: bool = False,
        base_key: str = "SC056",
    ):
        dlg = KeyDetectDialog(
            parent,
            capture_chord=capture_chord,
            allow_mouse=allow_mouse,
            initial_flx=False,
            base_key=base_key,
        )
        dlg.exec()
        return dlg.detected

    @staticmethod
    def detect_chord(
        parent=None,
        initial_flx: bool = True,
        base_key: str = "SC056",
        allow_mouse: bool = True,
        on_mods_live=None,
    ) -> DetectedShortcut | None:
        dlg = KeyDetectDialog(
            parent,
            capture_chord=True,
            allow_mouse=allow_mouse,
            initial_flx=initial_flx,
            base_key=base_key,
            on_mods_live=on_mods_live,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            return dlg.detected_result
        return None

    @staticmethod
    def detect_send_keys(parent=None, allow_mouse: bool = False) -> str:
        """التقاط ضغط أزرار مباشرة لصيغة Send (مثل ^c أو !{Tab} أو /)."""
        dlg = KeyDetectDialog(
            parent,
            capture_chord=True,
            allow_mouse=allow_mouse,
            initial_flx=False,
            output_mode="send_keys",
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            return dlg.detected or ""
        return ""


def run_chord_detect(
    parent,
    key_edit: QLineEdit,
    chk_flx: QAbstractButton,
    chk_ctrl: QAbstractButton,
    chk_shift: QAbstractButton,
    chk_alt: QAbstractButton,
    chk_win: QAbstractButton,
    base_key: str = "SC056",
) -> None:
    """يفتح حوار الاكتشاف الكامل مع تحديث مربعات المعدّلات حيًّا واسترجاعها عند الإلغاء."""
    saved = (
        chk_flx.isChecked(),
        chk_ctrl.isChecked(),
        chk_shift.isChecked(),
        chk_alt.isChecked(),
        chk_win.isChecked(),
    )

    def sync_mods(flx: bool, ctrl: bool, shift: bool, alt: bool, win: bool) -> None:
        for chk, val in (
            (chk_flx, flx),
            (chk_ctrl, ctrl),
            (chk_shift, shift),
            (chk_alt, alt),
            (chk_win, win),
        ):
            chk.setChecked(val)

    res = KeyDetectDialog.detect_chord(
        parent,
        initial_flx=saved[0],
        base_key=base_key,
        allow_mouse=True,
        on_mods_live=sync_mods,
    )
    if res is not None:
        sync_mods(res.flx, res.ctrl, res.shift, res.alt, res.win)
        key_edit.setText(res.key)
    else:
        sync_mods(*saved)


# ------------------------------------------------------------------ حوار التقاط نافذة


class WindowPickMixin:
    """منطق "انقر على نافذة لالتقاط ahk_exe الخاص بها"."""

    def pick_window_condition(self, line_edit):
        main = self.window()
        main.hide()
        QApplication.processEvents()
        info = QMessageBox(
            QMessageBox.Icon.Information,
            "التقاط نافذة",
            "انقر على النافذة المستهدفة خلال 12 ثانية.\n"
            "النقر على نوافذ هذه الأداة لا يُحتسب.",
        )
        info.show()
        QApplication.processEvents()
        QTimer.singleShot(450, info.hide)

        my_pid = os.getpid()

        def wait_for_click(timeout_ms):
            waited = 0
            while waited < 1500 and is_key_pressed(0x01):
                QApplication.processEvents()
                QThread.msleep(25)
                waited += 25
            while waited < timeout_ms:
                QApplication.processEvents()
                if is_key_pressed(0x01):
                    x, y = get_cursor_pos()
                    hwnd = window_from_point(x, y)
                    root = get_root_window(hwnd) if hwnd else None
                    if root and get_window_pid(root) != my_pid:
                        return True, root
                    release = 0
                    while release < 1500 and is_key_pressed(0x01):
                        QApplication.processEvents()
                        QThread.msleep(25)
                        release += 25
                        waited += 25
                    continue
                QThread.msleep(30)
                waited += 30
            return False, None

        clicked, root_hwnd = wait_for_click(12000)
        condition = ""
        if clicked:
            exe = get_window_exe(root_hwnd)
            if exe:
                condition = "ahk_exe " + exe

        info.hide()
        main.show()
        main.activateWindow()
        if condition:
            line_edit.setText(condition)
        elif clicked:
            QMessageBox.warning(
                main, "خطأ", "لم يتم العثور على عملية مرتبطة بالنافذة المختارة."
            )
        else:
            QMessageBox.warning(main, "خطأ", "لم يتم النقر على أي نافذة خلال المهلة.")

    def pick_window_app(self, line_edit):
        """اختيار تطبيق مثبّت أو مفتوح وتعيينه كشرط ahk_exe مباشر."""
        cond = AppPickerDialog.pick_window_condition(self)
        if cond:
            line_edit.setText(cond)


def add_window_condition_row(
    grid: QGridLayout,
    row: int,
    picker_owner: WindowPickMixin,
    cond_edit: QLineEdit,
    pick_tooltip: str = "",
) -> QPushButton:
    """يبني صف 'النافذة النشطة' مع حقلي الإدخال وزرّي اختيار تطبيق والتقاط نافذة."""
    grid.addWidget(make_field_label("النافذة النشطة (اختياري):"), row, 0)
    cond_row = QHBoxLayout()
    cond_row.setContentsMargins(0, 0, 0, 0)
    cond_row.setSpacing(8)
    cond_row.addWidget(cond_edit, 1)
    app_btn = make_button(
        "اختيار تطبيق",
        "app",
        tooltip="اختيار تطبيق مثبّت أو مفتوح لتعبئة ahk_exe تلقائياً دون الحاجة لالتقاط نافذته",
    )
    app_btn.clicked.connect(lambda _=False, e=cond_edit: picker_owner.pick_window_app(e))
    cond_row.addWidget(app_btn)
    grid.addLayout(cond_row, row, 1)

    pick_btn = make_button("التقاط نافذة", "crosshair", tooltip=pick_tooltip)
    pick_btn.clicked.connect(lambda _=False, e=cond_edit: picker_owner.pick_window_condition(e))
    grid.addWidget(pick_btn, row, 2)
    return app_btn


# ------------------------------------------------------------------ منتقي التطبيقات المثبتة والمفتوحة

_INSTALLED_APPS_CACHE = None


def list_running_apps() -> list[dict[str, str]]:
    """يجمع التطبيقات ذات النوافذ المرئية المفتوحة حاليًا مع مساراتها الفعلية."""
    items = []
    seen = set()
    my_pid = os.getpid()

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _lparam):
        if not _user32.IsWindowVisible(hwnd):
            return True
        if get_window_pid(hwnd) == my_pid:
            return True
        title = ctypes.create_unicode_buffer(256)
        _user32.GetWindowTextW(hwnd, title, 256)
        if not title.value.strip():
            return True
        exe_path = get_window_exe_path(hwnd)
        if not exe_path or exe_path.lower().endswith("\\applicationframehost.exe"):
            return True
        key = exe_path.lower()
        if key in seen:
            return True
        seen.add(key)
        base = os.path.splitext(os.path.basename(exe_path))[0]
        items.append(
            {
                "name": base,
                "subtitle": title.value.strip()[:60],
                "target": exe_path,
                "category": "running",
                "badge": "مفتوح الآن",
            }
        )
        return True

    _user32.EnumWindows(cb, 0)
    items.sort(key=lambda x: x["name"].lower())
    return items


_APP_ICON_CACHE: dict[str, QIcon] = {}
_FILE_ICON_PROVIDER = None
APPS_CACHE_FILE = os.path.join(SCRIPTS_DIR, "apps_cache.json")
APPS_CACHE_TTL_SEC = 86400
_UNINSTALLER_RE = re.compile(r"(unins\d*|uninstall|إلغاء[\s_]*التثبيت|إلغاء[\s_]*تثبيت)", re.I)
_LNK_EXE_ASCII_RE = re.compile(rb'((?:[A-Za-z]:|%[A-Za-z0-9_]+%)\\[^<>:"/|?*\x00-\x1f]{1,260}?\.exe)', re.I)
_LNK_EXE_TEXT_RE = re.compile(r'((?:[A-Za-z]:|%[A-Za-z0-9_]+%)\\[^<>:"/|?*\x00-\x1f]{1,260}?\.exe)', re.I)


def app_icon_for_entry(app: dict[str, str]) -> QIcon:
    """استخراج الأيقونة الحقيقية للتطبيق من ملف .exe/.lnk أو حزمة المتجر مع احتياطي متجهي."""
    global _FILE_ICON_PROVIDER
    target = (app.get("target") or "").strip()
    icon_path = (app.get("icon_path") or "").strip()
    cache_key = (icon_path or target).lower()
    if cache_key and cache_key in _APP_ICON_CACHE:
        return _APP_ICON_CACHE[cache_key]

    icon = QIcon()
    if target.lower().endswith((".exe", ".lnk")) and os.path.exists(target):
        if _FILE_ICON_PROVIDER is None:
            _FILE_ICON_PROVIDER = QFileIconProvider()
        icon = _FILE_ICON_PROVIDER.icon(QFileInfo(target))
    elif icon_path and os.path.exists(icon_path):
        pm = QPixmap(icon_path)
        if not pm.isNull():
            icon = QIcon(pm)

    if icon.isNull():
        icon = svg_icon(
            "app" if app.get("category") == "installed" else "play",
            "#38bdf8",
            22,
        )
    if cache_key:
        _APP_ICON_CACHE[cache_key] = icon
    return icon


def load_apps_disk_cache() -> tuple[list[dict[str, str]], float]:
    """يحمل قائمة التطبيقات المخزنة في القرص إن كانت صالحة وغير فارغة."""
    try:
        if not os.path.exists(APPS_CACHE_FILE):
            return [], 0.0
        with open(APPS_CACHE_FILE, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict) or data.get("version") != 2:
            return [], 0.0
        raw_apps = data.get("apps")
        if not isinstance(raw_apps, list) or not raw_apps:
            return [], 0.0
        clean: list[dict[str, str]] = []
        for entry in raw_apps:
            if not isinstance(entry, dict):
                continue
            name = (entry.get("name") or "").strip()
            target = (entry.get("target") or "").strip()
            if not name or not target:
                continue
            clean.append(
                {
                    "name": name,
                    "subtitle": (entry.get("subtitle") or target).strip(),
                    "target": target,
                    "icon_path": (entry.get("icon_path") or "").strip(),
                    "category": (entry.get("category") or "installed").strip(),
                    "badge": (entry.get("badge") or "برنامج مثبّت").strip(),
                }
            )
        if not clean:
            return [], 0.0
        ts = float(data.get("timestamp") or 0.0)
        return clean, ts
    except (OSError, ValueError, TypeError):
        return [], 0.0


def save_apps_disk_cache(rows: list[dict[str, str]]) -> None:
    """يحفظ قائمة التطبيقات في القرص بعملية ذرية عندما تكون غير فارغة."""
    if not rows:
        return
    tmp_path = APPS_CACHE_FILE + ".tmp"
    payload = {
        "version": 2,
        "timestamp": time.time(),
        "apps": rows,
    }
    try:
        with open(tmp_path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp_path, APPS_CACHE_FILE)
    except OSError:
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except OSError:
            pass


def _extract_exe_from_lnk(lnk_path: str) -> str:
    """يستخرج مسار .exe المستهدف مباشرة من ملف .lnk دون تشغيل PowerShell."""
    try:
        with open(lnk_path, "rb") as fh:
            raw = fh.read(32768)
    except OSError:
        return ""
    if not raw:
        return ""

    candidates: list[str] = []
    for m in _LNK_EXE_ASCII_RE.finditer(raw):
        try:
            candidates.append(m.group(1).decode("mbcs", errors="ignore"))
        except LookupError:
            candidates.append(m.group(1).decode("latin-1", errors="ignore"))
    for offset in (0, 1):
        txt = raw[offset:].decode("utf-16-le", errors="ignore")
        for m in _LNK_EXE_TEXT_RE.finditer(txt):
            candidates.append(m.group(1))

    for cand in candidates:
        expanded = os.path.expandvars(cand.strip())
        if _UNINSTALLER_RE.search(os.path.basename(expanded)):
            continue
        if os.path.isfile(expanded):
            return expanded
    return ""


def _resolve_store_logo(pkg_root: str, rel_logo: str) -> str:
    """يبحث عن أفضل ملف صورة لأيقونة تطبيق متجر ويندوز (PNG غير متباين ويفضل unplated)."""
    rel = (rel_logo or "").strip().replace("/", "\\").lstrip("\\")
    if not rel:
        return ""
    full = os.path.join(pkg_root, rel)
    if os.path.isfile(full):
        return full
    parent = os.path.dirname(full)
    stem, ext = os.path.splitext(os.path.basename(full))
    if not ext:
        ext = ".png"
    if not stem or not os.path.isdir(parent):
        return ""
    stem_l = stem.lower()
    ext_l = ext.lower()
    best_score = (-1, -1)
    best_path = ""
    fallback_score = (-1, -1)
    fallback_path = ""
    try:
        with os.scandir(parent) as it:
            for entry in it:
                if not entry.is_file():
                    continue
                nl = entry.name.lower()
                if not (nl.startswith(stem_l) and nl.endswith(ext_l)):
                    continue
                try:
                    size = entry.stat().st_size
                except OSError:
                    size = 0
                score = (1 if "unplated" in nl else 0, size)
                if "contrast" in nl:
                    if score > fallback_score:
                        fallback_score = score
                        fallback_path = entry.path
                else:
                    if score > best_score:
                        best_score = score
                        best_path = entry.path
    except OSError:
        return ""
    return best_path or fallback_path


def _parse_appx_manifest_apps(pkg_full_name: str, pkg_root: str) -> list[dict[str, str]]:
    """يقرأ AppxManifest.xml بسرعة لإرجاع تطبيقات المستخدم في الحزمة وتجاهل أُطر النظام."""
    parts = pkg_full_name.split("_")
    if len(parts) < 5:
        return []
    pkg_family = f"{parts[0]}_{parts[-1]}"
    short_raw = parts[0].rsplit(".", 1)[-1]
    clean_fallback = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", short_raw).strip() or short_raw

    manifest_path = os.path.join(pkg_root, "AppxManifest.xml")
    if not os.path.isfile(manifest_path):
        return []
    try:
        root = ET.parse(manifest_path).getroot()
    except (ET.ParseError, OSError):
        return []

    pkg_disp = ""
    pkg_logo = ""
    apps_found: list[dict[str, str]] = []
    for elem in root.iter():
        tag = elem.tag.rsplit("}", 1)[-1]
        if tag == "Framework" and (elem.text or "").strip().lower() == "true":
            return []
        if elem.attrib.get("Framework", "").strip().lower() == "true":
            return []
        if tag == "Properties":
            for child in elem:
                ctag = child.tag.rsplit("}", 1)[-1]
                txt = (child.text or "").strip()
                if ctag == "DisplayName" and txt and not txt.startswith("ms-resource:"):
                    pkg_disp = txt
                elif ctag == "Logo" and txt:
                    pkg_logo = txt

    for app_elem in root.iter():
        if app_elem.tag.rsplit("}", 1)[-1] != "Application":
            continue
        app_id = (app_elem.attrib.get("Id") or "").strip()
        if not app_id:
            continue
        ve = None
        for child in app_elem:
            if child.tag.rsplit("}", 1)[-1] == "VisualElements":
                ve = child
                break
        if ve is not None and (ve.attrib.get("AppListEntry") or "").strip().lower() == "none":
            continue
        disp = (ve.attrib.get("DisplayName") or "").strip() if ve is not None else ""
        if not disp or disp.startswith("ms-resource:"):
            disp = pkg_disp or clean_fallback
        rel_logo = ""
        if ve is not None:
            rel_logo = (
                (ve.attrib.get("Square44x44Logo") or "").strip()
                or (ve.attrib.get("Square150x150Logo") or "").strip()
            )
        if not rel_logo:
            rel_logo = pkg_logo
        icon_path = _resolve_store_logo(pkg_root, rel_logo) if rel_logo else ""
        target = f"explorer.exe shell:appsFolder\\{pkg_family}!{app_id}"
        apps_found.append(
            {
                "name": disp,
                "subtitle": target,
                "target": target,
                "icon_path": icon_path,
                "category": "installed",
                "badge": "تطبيق ويندوز",
            }
        )
    return apps_found


def discover_installed_apps(force_refresh: bool = False) -> list[dict[str, str]]:
    """يكتشف برامج سطح المكتب وتطبيقات المتجر مباشرة عبر Python/Win32 دون PowerShell."""
    global _INSTALLED_APPS_CACHE
    if _INSTALLED_APPS_CACHE is not None and not force_refresh:
        return list(_INSTALLED_APPS_CACHE)

    if not force_refresh:
        disk_rows, disk_ts = load_apps_disk_cache()
        if disk_rows and (time.time() - disk_ts) <= APPS_CACHE_TTL_SEC:
            _INSTALLED_APPS_CACHE = disk_rows
            return list(disk_rows)

    rows: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    seen_targets: set[str] = set()

    def _add_row(entry: dict[str, str], check_target_dup: bool = False):
        t_low = entry["target"].lower()
        if check_target_dup and t_low in seen_targets:
            return
        dedup = (entry["name"].lower(), t_low)
        if dedup in seen:
            return
        seen.add(dedup)
        seen_targets.add(t_low)
        rows.append(entry)

    # 1) اختصارات قائمة ابدأ (.lnk -> .exe أو .lnk مباشرة)
    start_roots = [
        os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs"),
        os.path.expandvars(r"%ProgramData%\Microsoft\Windows\Start Menu\Programs"),
    ]
    for sroot in start_roots:
        if not sroot or not os.path.isdir(sroot):
            continue
        for dirpath, _dirnames, filenames in os.walk(sroot):
            for fname in filenames:
                if not fname.lower().endswith(".lnk"):
                    continue
                name = os.path.splitext(fname)[0].strip()
                if not name or _UNINSTALLER_RE.search(name):
                    continue
                lnk_path = os.path.join(dirpath, fname)
                exe = _extract_exe_from_lnk(lnk_path)
                target = exe if exe else lnk_path
                _add_row(
                    {
                        "name": name,
                        "subtitle": target,
                        "target": target,
                        "icon_path": "",
                        "category": "installed",
                        "badge": "برنامج مثبّت",
                    }
                )

    # 2) مسارات التطبيقات المسجلة في السجل (App Paths)
    app_paths_subkey = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, app_paths_subkey, 0, winreg.KEY_READ) as root_key:
                sub_count = winreg.QueryInfoKey(root_key)[0]
                for idx in range(sub_count):
                    try:
                        sub_name = winreg.EnumKey(root_key, idx)
                        with winreg.OpenKey(root_key, sub_name, 0, winreg.KEY_READ) as sub_key:
                            val, _ = winreg.QueryValueEx(sub_key, "")
                    except OSError:
                        continue
                    if not isinstance(val, str) or not val.strip():
                        continue
                    exe = os.path.expandvars(val.strip().strip('"'))
                    if not os.path.isfile(exe):
                        low = exe.lower()
                        pos = low.find(".exe")
                        if pos != -1:
                            exe = exe[: pos + 4].strip().strip('"')
                    if not exe or not exe.lower().endswith(".exe") or not os.path.isfile(exe):
                        continue
                    if _UNINSTALLER_RE.search(os.path.basename(exe)):
                        continue
                    stem = os.path.splitext(sub_name)[0].strip()
                    if not stem:
                        continue
                    friendly = stem if any(c.isupper() for c in stem) else stem.replace("_", " ").title()
                    _add_row(
                        {
                            "name": friendly,
                            "subtitle": exe,
                            "target": exe,
                            "icon_path": "",
                            "category": "installed",
                            "badge": "برنامج مثبّت",
                        },
                        check_target_dup=True,
                    )
        except OSError:
            continue

    # 3) تطبيقات متجر ويندوز (Appx / MSIX من سجل AppModel)
    pkg_reg_path = r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\Repository\Packages"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, pkg_reg_path, 0, winreg.KEY_READ) as pkg_root_key:
            pkg_count = winreg.QueryInfoKey(pkg_root_key)[0]
            for idx in range(pkg_count):
                try:
                    pkg_full = winreg.EnumKey(pkg_root_key, idx)
                    with winreg.OpenKey(pkg_root_key, pkg_full, 0, winreg.KEY_READ) as pkey:
                        folder, _ = winreg.QueryValueEx(pkey, "PackageRootFolder")
                except OSError:
                    continue
                if not isinstance(folder, str) or not folder:
                    continue
                if "\\windows\\systemapps" in folder.lower() or not os.path.isdir(folder):
                    continue
                for app_entry in _parse_appx_manifest_apps(pkg_full, folder):
                    _add_row(app_entry)
    except OSError:
        pass

    rows.sort(key=lambda x: x["name"].lower())
    if rows:
        _INSTALLED_APPS_CACHE = rows
        save_apps_disk_cache(rows)
    return list(rows)


_ACTIVE_APP_WORKERS: set = set()


class _AppScanWorker(QThread):
    loaded = Signal(list)

    def __init__(self, force: bool = False, parent=None):
        super().__init__(parent)
        self._force = force

    def run(self):
        try:
            rows = discover_installed_apps(force_refresh=self._force)
        except Exception:
            rows = []
        self.loaded.emit(rows)


class AppPickerDialog(QDialog):
    """حوار سريع لاختيار تطبيق من البرامج المثبّتة أو المفتوحة أو متجر ويندوز."""

    def __init__(self, parent=None, window_mode: bool = False):
        global _INSTALLED_APPS_CACHE
        super().__init__(parent)
        self._window_mode = window_mode
        self.setWindowTitle(
            "اختيار تطبيق للنافذة النشطة (ahk_exe)" if window_mode else "اختيار تطبيق"
        )
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumSize(640, 500)
        self.selected_target = ""
        self._worker = None
        self._running_apps = list_running_apps()
        self._scan_needed = False
        if _INSTALLED_APPS_CACHE is not None:
            self._installed_apps = list(_INSTALLED_APPS_CACHE)
        else:
            disk_rows, disk_ts = load_apps_disk_cache()
            if disk_rows:
                _INSTALLED_APPS_CACHE = list(disk_rows)
                self._installed_apps = list(disk_rows)
                if (time.time() - disk_ts) > APPS_CACHE_TTL_SEC:
                    self._scan_needed = True
            else:
                self._installed_apps = []
                self._scan_needed = True
        self._scanning = self._scan_needed
        self._cat = "all"

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 18, 18, 16)
        lay.setSpacing(12)

        top = QHBoxLayout()
        top.setSpacing(10)
        self.search = make_search_field("ابحث باسم التطبيق أو مساره (مثل Chrome, Telegram, WhatsApp)…")
        self.search.textChanged.connect(self._render_list)
        top.addWidget(self.search, 1)
        self.refresh_btn = make_button("تحديث", "refresh", tooltip="إعادة فحص قائمة التطبيقات المثبّتة")
        self.refresh_btn.clicked.connect(self._rescan)
        top.addWidget(self.refresh_btn)
        lay.addLayout(top)

        cats = QHBoxLayout()
        cats.setSpacing(8)
        self._cat_group = QButtonGroup(self)
        self._cat_group.setExclusive(True)
        for key, label in (
            ("all", "كل التطبيقات"),
            ("running", "المفتوحة الآن"),
            ("installed", "البرامج المثبّتة" if self._window_mode else "المثبّتة والمتجر"),
        ):
            b = QPushButton(label)
            b.setObjectName("SegmentedBtn")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self._set_cat(k))
            self._cat_group.addButton(b)
            cats.addWidget(b)
            if key == "all":
                b.setChecked(True)
        cats.addStretch()
        self.status_lbl = QLabel("")
        self.status_lbl.setProperty("role", "hint")
        cats.addWidget(self.status_lbl)
        lay.addLayout(cats)

        self.list_widget = QListWidget()
        self.list_widget.setIconSize(QSize(26, 26))
        self.list_widget.setSpacing(2)
        self.list_widget.itemDoubleClicked.connect(lambda _i: self._choose())
        lay.addWidget(self.list_widget, 1)

        btns = QHBoxLayout()
        btns.setSpacing(10)
        ok_btn = make_button("اختيار التطبيق", "check", "PrimaryButton", icon_color="#f0f4ff")
        ok_btn.setDefault(True)
        ok_btn.clicked.connect(self._choose)
        cancel_btn = make_button("إلغاء", None, "GhostButton")
        cancel_btn.clicked.connect(self.reject)
        btns.addWidget(ok_btn)
        btns.addWidget(cancel_btn)
        btns.addStretch()
        lay.addLayout(btns)

        self._icon_queue: deque = deque()
        self._icon_timer = QTimer(self)
        self._icon_timer.setInterval(15)
        self._icon_timer.timeout.connect(self._pump_icon_batch)
        self._render_list()
        if self._scan_needed:
            self._start_scan(force=False)

    def _start_scan(self, force: bool):
        self._scanning = True
        self.status_lbl.setText("جارٍ قراءة تطبيقات النظام…")
        self.refresh_btn.setEnabled(False)
        worker = _AppScanWorker(force=force)
        _ACTIVE_APP_WORKERS.add(worker)
        worker.loaded.connect(self._on_loaded)
        worker.finished.connect(lambda w=worker: (_ACTIVE_APP_WORKERS.discard(w), w.deleteLater()))
        self._worker = worker
        worker.start()

    def _on_loaded(self, rows: list):
        self._scanning = False
        self._installed_apps = rows or []
        self.refresh_btn.setEnabled(True)
        self._render_list()

    def done(self, result: int):
        self._icon_timer.stop()
        self._icon_queue.clear()
        if self._worker is not None:
            try:
                self._worker.loaded.disconnect(self._on_loaded)
            except RuntimeError:
                pass
        super().done(result)

    def _rescan(self):
        self._running_apps = list_running_apps()
        self._start_scan(force=True)

    def _set_cat(self, cat: str):
        self._cat = cat
        self._render_list()

    def _render_list(self):
        self._icon_timer.stop()
        self._icon_queue.clear()
        self.list_widget.clear()
        term = self.search.text().strip().lower()
        pool = []
        if self._cat in ("all", "running"):
            pool.extend(self._running_apps)
        if self._cat in ("all", "installed"):
            pool.extend(self._installed_apps)
        shown = 0
        fallback_installed = svg_icon("app", "#38bdf8", 22)
        fallback_running = svg_icon("play", "#38bdf8", 22)
        for app in pool:
            t_low = app["target"].lower()
            if self._window_mode and (
                not t_low.endswith(".exe") or "shell:appsfolder\\" in t_low
            ):
                continue
            hay = f"{app['name']} {app['subtitle']} {app['target']}".lower()
            if term and term not in hay:
                continue
            sub_line = (
                f"ahk_exe {os.path.basename(app['target'])}  —  {app['target']}"
                if self._window_mode
                else app["target"]
            )
            cache_key = ((app.get("icon_path") or "").strip() or (app.get("target") or "").strip()).lower()
            cached_ico = _APP_ICON_CACHE.get(cache_key) if cache_key else None
            initial_ico = (
                cached_ico
                if cached_ico is not None
                else (fallback_installed if app.get("category") == "installed" else fallback_running)
            )
            item = QListWidgetItem(
                initial_ico,
                f"{app['name']}   [{app['badge']}]\n{sub_line}",
            )
            item.setTextAlignment(ALIGN_RTL)
            item.setData(Qt.ItemDataRole.UserRole, app["target"])
            self.list_widget.addItem(item)
            if cached_ico is None:
                self._icon_queue.append((item, app))
            shown += 1
        if self._icon_queue:
            self._icon_timer.start()
        if self._scanning and not self._installed_apps and self._cat != "running":
            self.status_lbl.setText("جارٍ قراءة تطبيقات النظام…")
        else:
            self.status_lbl.setText(f"{shown} تطبيق")

    def _pump_icon_batch(self):
        for _ in range(24):
            if not self._icon_queue:
                self._icon_timer.stop()
                return
            item, app = self._icon_queue.popleft()
            try:
                item.setIcon(app_icon_for_entry(app))
            except RuntimeError:
                pass
        if not self._icon_queue:
            self._icon_timer.stop()

    def _choose(self):
        item = self.list_widget.currentItem()
        if item is None:
            return
        raw_target = item.data(Qt.ItemDataRole.UserRole) or ""
        if not raw_target:
            return
        self.selected_target = (
            f"ahk_exe {os.path.basename(raw_target)}"
            if self._window_mode
            else raw_target
        )
        self.accept()

    @staticmethod
    def pick(parent=None) -> str:
        dlg = AppPickerDialog(parent)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            return dlg.selected_target
        return ""

    @staticmethod
    def pick_window_condition(parent=None) -> str:
        dlg = AppPickerDialog(parent, window_mode=True)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            return dlg.selected_target
        return ""


# ------------------------------------------------------------------ أنواع الإجراءات

ACTION_TYPES = [
    ("app", "فتح تطبيق", "app"),
    ("file", "فتح ملف", "file"),
    ("folder", "فتح مجلد", "folder"),
    ("send_keys", "ضغط أزرار محددة", "hotkey"),
    ("manual", "أمر يدوي", "terminal"),
    ("text", "إرسال نص", "message"),
    ("script_existing", "سكربت موجود", "script"),
    ("script_code", "كود سكربت جديد", "code"),
]

TYPE_INDEX = {code: i for i, (code, _label, _icon) in enumerate(ACTION_TYPES)}


def populate_action_combo(combo: QComboBox):
    combo.setIconSize(QSize(16, 16))
    for _code, label, icon_name in ACTION_TYPES:
        combo.addItem(svg_icon(icon_name, "#38bdf8", 15), label)


def build_action(atype, payload):
    """تحويل نوع الإضافة وقيمتها إلى سطر الإجراء المخزن في INI."""
    if atype in ("app", "file", "folder"):
        return "Run " + payload.strip()
    if atype == "manual":
        return payload.strip()
    if atype == "send_keys":
        return "Send " + payload.strip()
    if atype == "text":
        low = payload.lstrip().lower()
        if low.startswith(("{text}", "{raw}")):
            return "Send " + payload
        return "Send {Text}" + payload
    if atype == "script_existing":
        raise ValueError("script_existing يجب أن يُعالج عبر مسار خاص")
    raise ValueError(f"نوع غير معروف: {atype}")


# ------------------------------------------------------------------ حوار تعديل اختصار


class HotkeyEditDialog(WindowPickMixin, QDialog):
    """تعديل اختصار موجود — حوار مشروط (Modal) يمنع تضارب الحفظ."""

    MAX_INLINE_SCRIPT_BYTES = 150 * 1024

    def __init__(self, parent, cfg: FlxConfig, entry: HotkeyEntry, on_saved):
        super().__init__(parent)
        self.cfg = cfg
        self.entry = entry
        self.on_saved = on_saved
        self.setWindowTitle("تعديل الاختصار")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumWidth(620)
        self._build_ui()
        self._load_entry()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)
        root.setSpacing(12)

        self.preview_pill = ShortcutPreviewBar()

        key_card = PanelCard("تحديد الاختصار والنافذة", "hotkey", self.preview_pill)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)
        grid.setColumnStretch(1, 1)

        grid.addWidget(make_field_label("المفتاح:"), 0, 0)
        self.key_edit = QLineEdit()
        self.key_edit.textChanged.connect(self._update_preview)
        grid.addWidget(self.key_edit, 0, 1)
        self.detect_btn = make_button("اكتشاف", "detect")
        self.detect_btn.clicked.connect(self._detect_key)
        grid.addWidget(self.detect_btn, 0, 2)

        grid.addWidget(make_field_label("المعدّلات:"), 1, 0)
        mods_lay, checks = make_modifier_bar(self._update_preview)
        self.chk_flx, self.chk_ctrl, self.chk_shift, self.chk_alt, self.chk_win = checks
        grid.addLayout(mods_lay, 1, 1, 1, 2)

        self.cond_edit = QLineEdit()
        self.cond_edit.setPlaceholderText("مثال: ahk_exe explorer.exe")
        add_window_condition_row(grid, 2, self, self.cond_edit)

        key_card.body.addLayout(grid)
        root.addWidget(key_card)

        action_card = PanelCard("الإجراء وخيارات التشغيل", "sliders")
        self.action_stack = AdaptiveStackedWidget()

        simple_page = QWidget()
        sl = QVBoxLayout(simple_page)
        sl.setContentsMargins(0, 2, 0, 2)
        sl.setSpacing(6)
        sl.addWidget(make_field_label("سطر الإجراء في ملف الإعدادات:"))
        srow = QHBoxLayout()
        srow.setSpacing(8)
        self.simple_action = QLineEdit()
        srow.addWidget(self.simple_action, 1)
        detect_send_btn = make_button(
            "التقاط أزرار…",
            "detect",
            tooltip="اضغط زرًا أو تركيبة أزرار ليُكتب أمر Send بالحرف أو اسم المفتاح مباشرة",
        )
        detect_send_btn.clicked.connect(self._detect_send_keys)
        srow.addWidget(detect_send_btn)
        pick_app_btn = make_button(
            "اختيار تطبيق…",
            "app",
            tooltip="اختر برنامجًا مثبّتًا أو مفتوحًا ليُكتب أمر تشغيله تلقائيًا",
        )
        pick_app_btn.clicked.connect(self._pick_app)
        srow.addWidget(pick_app_btn)
        sl.addLayout(srow)
        self.action_stack.addWidget(simple_page)

        adv_page = QWidget()
        al = QVBoxLayout(adv_page)
        al.setContentsMargins(0, 2, 0, 2)
        al.setSpacing(8)
        mode_row = QHBoxLayout()
        mode_row.setSpacing(14)
        self.rb_existing = QRadioButton("سكربت موجود:")
        self.rb_code = QRadioButton("كود يدوي:")
        self.rb_existing.setChecked(True)
        mode_row.addWidget(self.rb_existing)
        mode_row.addWidget(self.rb_code)
        mode_row.addStretch()
        al.addLayout(mode_row)

        self.script_combo = QComboBox()
        self.script_combo.addItems(list_scripts())
        al.addWidget(self.script_combo)

        al.addWidget(make_field_label("أو حرّر الكود مباشرة (يُحفظ في ملف السكربت):"))
        self.code_edit = QPlainTextEdit()
        self.code_edit.setMinimumHeight(150)
        al.addWidget(self.code_edit)

        self.script_name_edit = QLineEdit()
        self.script_name_edit.setPlaceholderText("اسم ملف السكربت عند الحفظ (بدون .ahk)")
        al.addWidget(self.script_name_edit)

        self.rb_existing.toggled.connect(self._sync_adv_mode)
        self._sync_adv_mode()

        self.chk_admin = QCheckBox("تشغيل بصلاحيات المسؤول (بدون طلب UAC)")
        self.chk_admin.setToolTip(
            "يعمل فقط إذا شغّلت Flx.exe كمسؤول — لن يظهر طلب UAC عند كل استخدام."
        )
        al.addWidget(self.chk_admin)
        al.addWidget(make_field_label("مجلد العمل (اختياري):"))
        wd_row = QHBoxLayout()
        self.workdir_edit = QLineEdit()
        self.workdir_edit.setPlaceholderText("اتركه فارغًا لمجلد Scripts")
        browse_wd = make_button("تصفح…", "folder")
        browse_wd.clicked.connect(self._browse_workdir)
        wd_row.addWidget(self.workdir_edit, 1)
        wd_row.addWidget(browse_wd)
        al.addLayout(wd_row)

        self.action_stack.addWidget(adv_page)
        action_card.body.addWidget(self.action_stack)
        root.addWidget(action_card)

        btns = QHBoxLayout()
        btns.setSpacing(8)
        save_btn = make_button("حفظ", "save", "PrimaryButton", icon_color="#f0f4ff")
        save_btn.setDefault(True)
        save_btn.clicked.connect(self._save)
        del_btn = make_button("حذف", "trash", "DangerButton", icon_color="#fca5a5")
        del_btn.clicked.connect(self._delete)
        cancel_btn = make_button("إلغاء", None, "GhostButton")
        cancel_btn.clicked.connect(self.reject)
        self.locate_btn = make_button("فتح موقع السكربت", "folder")
        self.locate_btn.clicked.connect(self._open_location)
        btns.addWidget(save_btn)
        btns.addWidget(del_btn)
        btns.addWidget(cancel_btn)
        btns.addStretch()
        btns.addWidget(self.locate_btn)
        root.addLayout(btns)

    def _update_preview(self, *_):
        self.preview_pill.set_combo(
            self.chk_flx.isChecked(),
            self.chk_ctrl.isChecked(),
            self.chk_shift.isChecked(),
            self.chk_alt.isChecked(),
            self.chk_win.isChecked(),
            self.key_edit.text(),
        )

    def _pick_app(self):
        target = AppPickerDialog.pick(self)
        if target:
            self.simple_action.setText(f"Run {target}")

    def _detect_send_keys(self):
        combo = KeyDetectDialog.detect_send_keys(self)
        if not combo:
            return
        cur = self.simple_action.text().strip()
        if cur.lower().startswith("send "):
            self.simple_action.setText(f"{cur}{combo}")
        else:
            self.simple_action.setText(f"Send {combo}")

    def _sync_adv_mode(self):
        self.script_combo.setEnabled(self.rb_existing.isChecked())
        self.code_edit.setEnabled(not self.rb_existing.isChecked())
        self.script_name_edit.setEnabled(not self.rb_existing.isChecked())

    def _detect_key(self):
        run_chord_detect(
            self,
            self.key_edit,
            self.chk_flx,
            self.chk_ctrl,
            self.chk_shift,
            self.chk_alt,
            self.chk_win,
            base_key=self.cfg.get_base_hotkey(),
        )

    def _load_entry(self):
        e = self.entry
        raw_key = display_key(e.key)
        m = re.match(r"^([+^!#]*)(.+)$", raw_key)
        mod_prefix, base_key = (m.group(1), m.group(2)) if m else ("", raw_key)
        self.key_edit.setText(base_key)
        self.cond_edit.setText(e.condition)
        self.chk_flx.setChecked(e.kind != "noflx")
        self.chk_ctrl.setChecked("^" in mod_prefix)
        self.chk_shift.setChecked("+" in mod_prefix)
        self.chk_alt.setChecked("!" in mod_prefix)
        self.chk_win.setChecked("#" in mod_prefix)
        self._update_preview()

        self._editing_script = bool(e.is_script_action)
        if self._editing_script:
            self.action_stack.setCurrentIndex(1)
            path = e.resolved_script_path(BASE_DIR)
            too_big = False
            size_kb = 0
            if path and os.path.exists(path):
                try:
                    size_kb = os.path.getsize(path) // 1024
                    too_big = size_kb * 1024 > self.MAX_INLINE_SCRIPT_BYTES
                except OSError:
                    too_big = False
            if path and os.path.exists(path) and not too_big:
                try:
                    with open(path, encoding="utf-8-sig", errors="replace") as f:
                        self.code_edit.setPlainText(f.read())
                except OSError:
                    too_big = True
            elif too_big:
                self.code_edit.setPlaceholderText(
                    f"الملف كبير على العرض هنا ({size_kb} KB).\n"
                    'استخدم "سكربت موجود" للاحتفاظ به كما هو، أو زر "فتح موقع السكربت" '
                    "لتحريره بمحرر خارجي."
                )
            script_stem = (
                os.path.splitext(os.path.basename(path))[0]
                if path
                else os.path.splitext(
                    os.path.basename(_extract_ahk_script_target(e.action) or e.action)
                )[0]
            )
            self.script_name_edit.setText(script_stem)
            idx = self.script_combo.findText(script_stem)
            if idx >= 0:
                self.script_combo.setCurrentIndex(idx)
            self.rb_code.setEnabled(not too_big)
            if too_big:
                self.rb_existing.setChecked(True)
                self.rb_code.setToolTip("معطّل لأن ملف السكربت كبير جدًا على التحرير المضمّن")
            self.locate_btn.setVisible(True)
            opts = self.cfg.get_script_options(e.fullkey)
            self.chk_admin.setChecked(bool(opts.get("admin")))
            self.workdir_edit.setText(opts.get("dir", ""))
        else:
            self.action_stack.setCurrentIndex(0)
            self.simple_action.setText(e.action)
            self.locate_btn.setVisible(False)
        self.adjustSize()

    def _compose_fullkey(self):
        key = self.key_edit.text().strip()
        if not key:
            raise ValueError("يرجى إدخال مفتاح.")
        prefix = (
            ("^" if self.chk_ctrl.isChecked() else "")
            + ("+" if self.chk_shift.isChecked() else "")
            + ("!" if self.chk_alt.isChecked() else "")
            + ("#" if self.chk_win.isChecked() else "")
        )
        return join_fullkey(prefix + key, self.cond_edit.text().strip())

    def _ask_script_name(self, default):
        name, ok = QInputDialog.getText(
            self, "اسم السكربت", "أدخل اسمًا للسكربت (بدون .ahk):", text=default
        )
        if not ok or not name.strip():
            return None
        name = name.strip()
        if not name.lower().endswith(".ahk"):
            name += ".ahk"
        return name

    def _write_script_file(self, filename, content):
        path = os.path.join(SCRIPTS_DIR, filename)
        try:
            with open(path, "w", encoding="utf-8-sig", newline="\r\n") as f:
                f.write(content.rstrip("\n") + "\n")
        except OSError as exc:
            QMessageBox.critical(self, "خطأ", f"فشل حفظ ملف السكربت:\n{exc}")
            return None
        return path

    def _check_script_name_conflict(self, script_path_rel, exclude_fullkey):
        return find_script_file_conflict(self.cfg, script_path_rel, exclude_fullkey)

    def _save(self):
        try:
            new_fullkey = self._compose_fullkey()
        except ValueError as exc:
            QMessageBox.warning(self, "خطأ", str(exc))
            return

        use_flx = self.chk_flx.isChecked()
        old = self.entry
        exclude_fk = None if self._is_new_entry(old) else old.fullkey
        is_script_edit = getattr(self, "_editing_script", old.kind == "advanced")
        kind = (
            "advanced"
            if use_flx and is_script_edit
            else ("noflx" if not use_flx else "simple")
        )
        conflict = self.cfg.find_conflict(
            new_fullkey,
            exclude_kind=(None if self._is_new_entry(old) else old.kind),
            exclude_fullkey=exclude_fk,
            target_kind=kind,
        )
        if conflict:
            ans = QMessageBox.question(
                self,
                "تحذير",
                f"المفتاح مستخدم بالفعل:\n{describe_conflict(conflict)}\nهل تريد استبداله؟",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return

        try:
            if is_script_edit:
                if self.rb_existing.isChecked():
                    name = self.script_combo.currentText().strip()
                    if not name:
                        QMessageBox.warning(self, "خطأ", "اختر سكربتًا من القائمة.")
                        return
                    rel = ("Scripts\\" + name + ".ahk") if use_flx else (name + ".ahk")
                    if not os.path.exists(os.path.join(SCRIPTS_DIR, name + ".ahk")):
                        QMessageBox.warning(self, "خطأ", "السكربت غير موجود: " + name)
                        return
                    clash = self._check_script_name_conflict(rel, exclude_fk or new_fullkey)
                    if clash:
                        QMessageBox.warning(
                            self,
                            "خطأ",
                            f"السكربت مستخدم بالفعل لاختصار آخر:\n{clash.fullkey}",
                        )
                        return
                    kind = "advanced" if use_flx else "noflx"
                    old_target, old_args = split_ahk_action(old.action)
                    old_stem = (
                        os.path.splitext(os.path.basename(old_target))[0].lower()
                        if old_target
                        else ""
                    )
                    if old_args and old_stem == name.lower():
                        new_action = f"{rel} {old_args}"
                    else:
                        new_action = rel
                else:
                    code = self.code_edit.toPlainText()
                    if not code.strip():
                        QMessageBox.warning(self, "خطأ", "يرجى إدخال كود السكربت.")
                        return
                    warn = v2_syntax_warning(code)
                    if warn and not confirm_v2_code(self, warn):
                        return
                    default_name = strip_modifiers(split_fullkey(new_fullkey)[0]) or "script"
                    name = self._ask_script_name(self.script_name_edit.text() or default_name)
                    if not name:
                        return
                    clash = self._check_script_name_conflict(
                        "Scripts\\" + name, exclude_fk or new_fullkey
                    )
                    if clash:
                        QMessageBox.warning(
                            self,
                            "خطأ",
                            f"اسم السكربت مستخدم بالفعل لاختصار آخر:\n{clash.fullkey}",
                        )
                        return
                    self._write_script_file(name, code)
                    new_action = ("Scripts\\" + name) if use_flx else name
                    kind = "advanced" if use_flx else "noflx"
            else:
                action_text = self.simple_action.text().strip()
                if not action_text:
                    QMessageBox.warning(self, "خطأ", "يرجى إدخال الإجراء.")
                    return
                new_action = action_text
                kind = "simple" if use_flx else "noflx"

            preserved_opts = None
            if (
                old.kind != "advanced"
                and kind in ("advanced", "noflx")
                and _extract_ahk_script_target(new_action) is not None
                and not self._is_new_entry(old)
            ):
                preserved_opts = self.cfg.get_script_options(old.fullkey)
            if not self._is_new_entry(old) and (
                old.fullkey.lower() != new_fullkey.lower()
                or (old.kind == "noflx") != (kind == "noflx")
            ):
                self.cfg.remove_hotkey(old.kind, old.fullkey)
            self.cfg.upsert_hotkey(kind, new_fullkey, new_action)
            if (
                is_script_edit
                and kind in ("advanced", "noflx")
                and _extract_ahk_script_target(new_action) is not None
            ):
                self.cfg.set_script_options(
                    new_fullkey,
                    self.chk_admin.isChecked(),
                    self.workdir_edit.text().strip(),
                )
            elif preserved_opts is not None:
                self.cfg.set_script_options(
                    new_fullkey,
                    bool(preserved_opts.get("admin")),
                    preserved_opts.get("dir", ""),
                )
            elif not self.cfg.has_script_for_fullkey(new_fullkey):
                self.cfg.set_script_options(new_fullkey, False, "")
            self.cfg.save()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "خطأ", f"فشل الحفظ:\n{exc}")
            return

        post_reload()
        self.on_saved()
        self.accept()

    @staticmethod
    def _is_new_entry(entry):
        return entry is None or getattr(entry, "kind", None) is None

    def _delete(self):
        if self._is_new_entry(self.entry):
            self.reject()
            return
        cond_text = self.entry.condition or "غير محدد"
        ans = QMessageBox.question(
            self,
            "تأكيد",
            f'هل تريد حذف الاختصار "{display_key(self.entry.key)}" '
            f'مع شرط النافذة "{cond_text}"؟',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        self.cfg.remove_hotkey(self.entry.kind, self.entry.fullkey)
        self.cfg.save()
        post_reload()
        self.on_saved()
        self.accept()

    def _open_location(self):
        path = self.entry.resolved_script_path(BASE_DIR)
        if path and os.path.exists(path):
            subprocess.run(["explorer.exe", "/select,", path], check=False)
        else:
            QMessageBox.warning(self, "خطأ", "لا يمكن العثور على موقع السكربت.")

    def _browse_workdir(self):
        path = QFileDialog.getExistingDirectory(self, "اختر مجلد العمل")
        if path:
            self.workdir_edit.setText(path)


def describe_conflict(entry):
    return f"{display_key(entry.key)} -> {entry.action[:80]} ({entry.type_label})"


INTERNAL_HELPER_SCRIPTS = (
    "gdip.ahk",
    "cybercapsule.ahk",
    "flxutils.ahk",
    "flxcapturefx.ahk",
    "textexpander.ahk",
    "enableflxuia.ahk",
)


def list_scripts():
    files = sorted(glob.glob(os.path.join(SCRIPTS_DIR, "*.ahk")))
    return [
        os.path.splitext(os.path.basename(f))[0]
        for f in files
        if os.path.basename(f).lower() not in INTERNAL_HELPER_SCRIPTS
    ]


# ------------------------------------------------------------------ فحص صيغة v2

V2_MARKERS = ("#Requires AutoHotkey v2", "#Requires AutoHotkey")


def v2_syntax_warning(code):
    """يكشف كودًا بصيغة AutoHotkey v2 — محرك Flx يشغل السكربتات بـ v1 فتنكسر."""
    head = "\n".join(code.splitlines()[:30])
    for marker in V2_MARKERS:
        if marker in head:
            return f"السكربت يطلب AutoHotkey v2 صراحة: {marker}"
    for line in code.splitlines():
        if line.lstrip().startswith(";"):
            continue
        if re.search(r"(:=\s*|\(\s*)'", line):
            return "نصوص بعلامة اقتباس مفردة '…' — صيغة v2 فقط (v1 يستخدم \"…\" حصريًا)"
    return None


def confirm_v2_code(parent, reason):
    ans = QMessageBox.question(
        parent,
        "تحذير: الكود يبدو بصيغة AutoHotkey v2",
        f"{reason}\n\nمحرك Flx يشغّل السكربتات بـ AutoHotkey v1 —"
        " هذا السكربت سينكسر عند التشغيل غالبًا\n"
        "(الخطأ النموذجي: leftmost character is illegal in an expression).\n\n"
        'الحل: أعد كتابته بصيغة v1 (النصوص "…" فقط).\n'
        "حفظه كما هو رغم ذلك؟",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No,
    )
    return ans == QMessageBox.StandardButton.Yes


# ------------------------------------------------------------------ جدول الاختصارات المشترك

HOTKEY_COLUMNS = ["المفتاح", "النافذة", "الإجراء", "النوع"]

MONO_FONT = QFont("Consolas", 9)
MISSING_MARKER = "  — الملف غير موجود"
SHADOWED_MARKER = "  [مظلّل بمتقدم]"
_SCRIPT_TEXT_CACHE = {}


def is_run_target_missing(action: str) -> bool:
    """يفحص إن كان أمر Run يشير لمسار محلي مفقود على قرص متصل (بلا إنذارات كاذبة للويب أو UWP)."""
    m = re.match(r"^run(?:\s*,\s*|\s+)(.+)$", (action or "").strip(), re.IGNORECASE)
    if not m:
        return False
    payload = m.group(1).strip()
    low = payload.lower()
    if any(proto in low for proto in ("http://", "https://", "shell:", "ms-", "mailto:")):
        return False
    if payload.startswith('"'):
        end_q = payload.find('"', 1)
        if end_q == -1:
            return False
        candidate = payload[1:end_q].strip()
    else:
        ext_m = re.match(
            r"^(.+?\.(?:exe|bat|cmd|lnk|ahk|msc))(?=\s|$)", payload, re.IGNORECASE
        )
        candidate = ext_m.group(1).strip() if ext_m else payload
    candidate = os.path.expandvars(candidate.strip().strip('"').replace("/", "\\"))
    cand_low = candidate.lower()
    if not re.match(r"^(?:[a-z]:\\|\\\\)", cand_low):
        return False
    if "\\program files\\windowsapps\\" in cand_low:
        return False
    drive, _ = os.path.splitdrive(candidate)
    if drive and not os.path.exists(drive + os.sep):
        return False
    return not os.path.exists(candidate)


def read_script_cached(path: str) -> str:
    """قراءة سريعة ومخبأة لمحتوى ملف .ahk لدعم البحث داخل المحتوى بدون تأخير."""
    if not path or not os.path.isfile(path):
        return ""
    try:
        mtime = os.stat(path).st_mtime_ns
    except OSError:
        return ""
    cached = _SCRIPT_TEXT_CACHE.get(path)
    if cached is not None and cached[0] == mtime:
        return cached[1]
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as f:
            txt = f.read().lower()
    except OSError:
        txt = ""
    _SCRIPT_TEXT_CACHE[path] = (mtime, txt)
    return txt


_MOD_ALIASES = {
    "flx": "flx",
    "ctrl": "ctrl",
    "control": "ctrl",
    "كترل": "ctrl",
    "كنترول": "ctrl",
    "shift": "shift",
    "شفت": "shift",
    "alt": "alt",
    "الت": "alt",
    "win": "win",
    "ويندوز": "win",
}

_MOD_PREFIX_SYMBOL = {
    "ctrl": "^",
    "shift": "+",
    "alt": "!",
    "win": "#",
}


def _extract_key_mods(entry: HotkeyEntry, raw: str) -> set[str]:
    mods: set[str] = set()
    if entry.kind != "noflx":
        mods.add("flx")
    if "^" in raw:
        mods.add("ctrl")
    if "+" in raw:
        mods.add("shift")
    if "!" in raw:
        mods.add("alt")
    if "#" in raw:
        mods.add("win")
    return mods


def _build_key_search_blob(entry: HotkeyEntry) -> str:
    raw = display_key(entry.key)
    base = strip_modifiers(raw).upper()
    parts = [entry.key, raw, base]
    if entry.kind != "noflx":
        parts.append("flx")
    if "^" in raw:
        parts.extend(["ctrl", "control", "كترل", "كنترول"])
    if "+" in raw:
        parts.extend(["shift", "شفت"])
    if "!" in raw:
        parts.extend(["alt", "الت"])
    if "#" in raw:
        parts.extend(["win", "ويندوز"])
    hint = describe_physical_key(base)
    if hint and hint.upper() != base:
        parts.append(hint)
    return " ".join(parts).lower()


def _match_base_key_token(meta: dict, tok: str) -> bool:
    key_base = meta.get("key_base", "")
    key_hint = meta.get("key_hint", "")
    key_raw = meta.get("key_raw", "")
    if len(tok) == 1:
        return tok == key_base or tok == key_hint
    return (tok in key_base) or (tok in key_hint) or (tok in key_raw)


def _match_key_query(meta: dict, term: str) -> bool:
    """مطابقة دقيقة لاستعلامات المفاتيح والاختصارات دون تداخل أسماء المعدّلات مع الحروف."""
    q = (term or "").strip().lower()
    if not q:
        return True
    key_mods = meta.get("key_mods", set())
    key_raw = meta.get("key_raw", "")
    key_shown = meta.get("key_shown", "")

    if len(q) >= 2 and q[0] in "^+!#" and any(ch not in "^+!#" for ch in q):
        return q in key_raw or q in key_shown

    if len(q) > 1 and any(ch not in "+ " for ch in q) and ("+" in q or " " in q):
        tokens = [t for t in re.split(r"[\s+]+", q) if t]
        if not tokens:
            return False
        for tok in tokens:
            mod_name = _MOD_ALIASES.get(tok)
            if mod_name is not None:
                if mod_name not in key_mods:
                    return False
            elif not _match_base_key_token(meta, tok):
                return False
        return True

    mod_name = _MOD_ALIASES.get(q)
    if mod_name is not None:
        return mod_name in key_mods
    return _match_base_key_token(meta, q)


def fill_table(table: QTableWidget, entries):
    was_sorting = table.isSortingEnabled()
    table.setUpdatesEnabled(False)
    table.setSortingEnabled(False)
    adv_keys = {e.fullkey.lower() for e in entries if e.kind == "advanced"}
    try:
        table.setRowCount(len(entries))
        for row, entry in enumerate(entries):
            shown_key = display_key(entry.key)
            base_code = strip_modifiers(shown_key).upper()
            hint = describe_physical_key(base_code)
            item_key = QTableWidgetItem("\u200e" + shown_key)
            item_key.setFont(MONO_FONT)
            item_key.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            item_key.setData(Qt.ItemDataRole.UserRole, (entry.kind, entry.fullkey))

            script_path = entry.resolved_script_path(BASE_DIR) or ""
            is_missing = (
                (entry.is_script_action and not os.path.exists(script_path))
                or (not entry.is_script_action and is_run_target_missing(entry.action))
            )
            is_shadowed = entry.kind == "simple" and entry.fullkey.lower() in adv_keys
            meta = {
                "kind": entry.kind,
                "missing": is_missing,
                "shadowed": is_shadowed,
                "key_raw": entry.key.lower(),
                "key_shown": shown_key.lower(),
                "key_base": base_code.lower(),
                "key_hint": (hint or "").lower(),
                "key_mods": _extract_key_mods(entry, shown_key),
                "key_blob": _build_key_search_blob(entry),
                "cond_blob": (entry.condition or "كل النوافذ").lower(),
                "action_blob": f"{entry.action} {entry.type_label}".lower(),
                "script_path": script_path if entry.is_script_action else "",
            }
            item_key.setData(Qt.ItemDataRole.UserRole + 1, meta)
            tip_key = entry.fullkey
            if hint and hint.upper() != base_code and base_code.startswith(("SC", "VK")):
                tip_key = f"{entry.fullkey}  —  {hint}"
            item_key.setToolTip(tip_key)
            table.setItem(row, 0, item_key)
            table.setItem(row, 1, QTableWidgetItem(entry.condition or "كل النوافذ"))
            action_display = entry.action
            if is_missing:
                action_display += MISSING_MARKER
            elif is_shadowed:
                action_display += SHADOWED_MARKER
            item_action = QTableWidgetItem("\u200e" + action_display)
            item_action.setFont(MONO_FONT)
            item_action.setData(Qt.ItemDataRole.UserRole, entry.action)
            item_action.setTextAlignment(
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
            )
            tip_action = entry.action
            if is_shadowed:
                tip_action += "\n\nتنبيه: هذا الاختصار البسيط مظلّل لوجود سكربت متقدم بالاسم والشرط نفسهما."
            item_action.setToolTip(tip_action)
            if is_missing:
                item_action.setForeground(QColor("#fca5a5"))
            elif is_shadowed:
                item_action.setForeground(QColor("#fbbf24"))
            table.setItem(row, 2, item_action)
            item_type = QTableWidgetItem(entry.type_label)
            item_type.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            table.setItem(row, 3, item_type)
    finally:
        table.setSortingEnabled(was_sorting)
        table.setUpdatesEnabled(True)
    return table.rowCount()


def _merge_spans(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    if not spans:
        return []
    spans.sort()
    merged = [spans[0]]
    for start, end in spans[1:]:
        prev_s, prev_e = merged[-1]
        if start <= prev_e:
            merged[-1] = (prev_s, max(prev_e, end))
        else:
            merged.append((start, end))
    return merged


def _find_all_ci(haystack_lower: str, needle_lower: str, min_idx: int = 0) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    if not needle_lower:
        return spans
    pos = max(0, min_idx)
    step = len(needle_lower)
    while True:
        idx = haystack_lower.find(needle_lower, pos)
        if idx == -1:
            break
        spans.append((idx, idx + step))
        pos = idx + step
    return spans


def _find_key_col_spans(text: str, term: str) -> list[tuple[int, int]]:
    q = (term or "").strip().lower()
    if not q or not text:
        return []
    low = text.lower()
    # تخطي علامة LRM وبادئات المعدّلات (^ + ! #) عند البحث عن حرف مفرد
    prefix_end = 0
    while prefix_end < len(low) and low[prefix_end] == "\u200e":
        prefix_end += 1
    base_start = prefix_end
    while base_start < len(low) - 1 and low[base_start] in "^+!#":
        base_start += 1

    if len(q) >= 2 and q[0] in "^+!#" and any(ch not in "^+!#" for ch in q):
        return _find_all_ci(low, q, prefix_end)

    if len(q) > 1 and any(ch not in "+ " for ch in q) and ("+" in q or " " in q):
        tokens = [t for t in re.split(r"[\s+]+", q) if t]
    else:
        tokens = [q]

    spans: list[tuple[int, int]] = []
    for tok in tokens:
        mod_name = _MOD_ALIASES.get(tok)
        if mod_name is not None:
            sym = _MOD_PREFIX_SYMBOL.get(mod_name)
            if sym:
                idx = low.find(sym, prefix_end, base_start)
                if idx != -1:
                    spans.append((idx, idx + 1))
        elif len(tok) == 1:
            spans.extend(_find_all_ci(low, tok, base_start))
        else:
            spans.extend(_find_all_ci(low, tok, prefix_end))
    return _merge_spans(spans)


class SearchHighlightDelegate(QStyledItemDelegate):
    """يرسم شارات المفاتيح والأنواع بأسلوب Cursor Studio ويُضيء الحروف المطابقة للبحث."""

    _PILL_BG = QColor(56, 189, 248, 72)
    _PILL_BORDER = QColor(56, 189, 248, 220)
    _HL_FG = QColor("#ffffff")
    _KIND_STYLES = {
        "simple": (QColor(56, 189, 248, 36), QColor(56, 189, 248, 150), QColor("#7dd3fc")),
        "advanced": (QColor(236, 72, 153, 36), QColor(236, 72, 153, 150), QColor("#f9a8d4")),
        "noflx": (QColor(168, 85, 247, 38), QColor(168, 85, 247, 155), QColor("#d8b4fe")),
    }

    def _match_spans(self, text: str, col: int, term: str, scope: str) -> list[tuple[int, int]]:
        if not term or not text:
            return []
        if col == 0 and scope in ("all", "key"):
            return _find_key_col_spans(text, term)
        if col == 1 and scope in ("all", "window"):
            return _merge_spans(_find_all_ci(text.lower(), term))
        if col == 2 and scope in ("all", "action", "content"):
            return _merge_spans(_find_all_ci(text.lower(), term))
        return []

    def _row_kind(self, index) -> str:
        model = index.model()
        if model is None:
            return "simple"
        key_idx = model.index(index.row(), 0)
        meta = key_idx.data(Qt.ItemDataRole.UserRole + 1)
        if isinstance(meta, dict):
            return str(meta.get("kind") or "simple")
        return "simple"

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        table = option.widget
        col = index.column()
        term = ((table.property("search_term") or "") if table else "").strip().lower()
        scope = (table.property("search_scope") or "all") if table else "all"
        raw_text = index.data(Qt.ItemDataRole.DisplayRole) or ""
        spans = self._match_spans(raw_text, col, term, scope) if term else []

        # عمود النوع (3): شارة لونية أنيقة بأسلوب Cursor Studio
        if col == 3 and raw_text:
            opt = QStyleOptionViewItem(option)
            self.initStyleOption(opt, index)
            style = opt.widget.style() if opt.widget else QApplication.style()
            opt.text = ""
            style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)

            kind = self._row_kind(index)
            bg_c, bd_c, fg_c = self._KIND_STYLES.get(kind, self._KIND_STYLES["simple"])
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            f = QFont(opt.font)
            f.setPointSizeF(max(8.2, f.pointSizeF() - 0.8))
            f.setWeight(QFont.Weight.DemiBold)
            painter.setFont(f)
            fm = painter.fontMetrics()
            pw = min(option.rect.width() - 12, fm.horizontalAdvance(raw_text) + 18)
            ph = min(23, option.rect.height() - 10)
            px = option.rect.x() + (option.rect.width() - pw) // 2
            py = option.rect.y() + (option.rect.height() - ph) // 2
            pill = QRect(px, py, pw, ph)
            painter.setBrush(bg_c)
            painter.setPen(QPen(bd_c, 1))
            painter.drawRoundedRect(pill, 6, 6)
            painter.setPen(fg_c)
            painter.drawText(pill, Qt.AlignmentFlag.AlignCenter, raw_text)
            painter.restore()
            return

        # عمود المفتاح (0): رقاقة مفتاح داكنة مع دعم إضاءة البحث وترتيب LTR دقيق للمعدّلات
        if col == 0 and raw_text:
            opt = QStyleOptionViewItem(option)
            self.initStyleOption(opt, index)
            style = opt.widget.style() if opt.widget else QApplication.style()
            opt.text = ""
            style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)

            kind = self._row_kind(index)
            _, bd_c, _ = self._KIND_STYLES.get(kind, self._KIND_STYLES["simple"])
            clean = raw_text.lstrip("\u200e")
            shift = len(raw_text) - len(clean)
            clean_spans = [(max(0, s - shift), max(0, e - shift)) for s, e in spans if e > shift]

            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
            painter.setFont(opt.font)
            fm = painter.fontMetrics()
            tw = fm.horizontalAdvance(clean)
            pw = min(option.rect.width() - 10, max(30, tw + 20))
            ph = min(25, option.rect.height() - 10)
            px = option.rect.x() + (option.rect.width() - pw) // 2
            py = option.rect.y() + (option.rect.height() - ph) // 2
            cap = QRect(px, py, pw, ph)
            painter.setBrush(QColor("#1c2233"))
            cap_border = QColor(bd_c.red(), bd_c.green(), bd_c.blue(), 175 if clean_spans else 105)
            painter.setPen(QPen(cap_border, 1))
            painter.drawRoundedRect(cap, 6, 6)

            if not clean_spans:
                painter.setPen(QColor("#f1f5f9"))
                painter.drawText(cap, Qt.AlignmentFlag.AlignCenter, "\u200e" + clean)
            else:
                x = cap.x() + max(4, (cap.width() - tw) // 2)
                y_base = cap.y() + (cap.height() + fm.ascent() - fm.descent()) // 2
                cursor = 0
                for s, e in clean_spans:
                    if s > cursor:
                        seg = clean[cursor:s]
                        painter.setPen(QColor("#9ba6bc"))
                        for ch in seg:
                            painter.drawText(x, y_base, ch)
                            x += fm.horizontalAdvance(ch)
                    hl = clean[s:e]
                    hl_w = fm.horizontalAdvance(hl)
                    pill = QRect(x - 2, cap.y() + 2, hl_w + 4, cap.height() - 4)
                    painter.setBrush(self._PILL_BG)
                    painter.setPen(QPen(self._PILL_BORDER, 1))
                    painter.drawRoundedRect(pill, 4, 4)
                    bold_f = QFont(opt.font)
                    bold_f.setBold(True)
                    painter.setFont(bold_f)
                    painter.setPen(self._HL_FG)
                    for ch in hl:
                        painter.drawText(x, y_base, ch)
                        x += fm.horizontalAdvance(ch)
                    painter.setFont(opt.font)
                    cursor = e
                if cursor < len(clean):
                    painter.setPen(QColor("#9ba6bc"))
                    for ch in clean[cursor:]:
                        painter.drawText(x, y_base, ch)
                        x += fm.horizontalAdvance(ch)
            painter.restore()
            return

        if not spans:
            super().paint(painter, option, index)
            return

        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        style = opt.widget.style() if opt.widget else QApplication.style()
        opt.text = ""
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)

        text_rect = style.subElementRect(QStyle.SubElement.SE_ItemViewItemText, opt, opt.widget)
        if text_rect.width() <= 4:
            return

        painter.save()
        painter.setClipRect(text_rect)
        painter.setFont(opt.font)
        fm = painter.fontMetrics()

        fg_role = QPalette.ColorRole.HighlightedText if (opt.state & QStyle.StateFlag.State_Selected) else QPalette.ColorRole.Text
        fg_brush = index.data(Qt.ItemDataRole.ForegroundRole)
        normal_color = fg_brush.color() if isinstance(fg_brush, QColor) else (
            fg_brush if hasattr(fg_brush, "color") else opt.palette.color(fg_role)
        )
        if hasattr(normal_color, "color"):
            normal_color = normal_color.color()

        display_text = raw_text
        total_w = fm.horizontalAdvance(display_text)
        if total_w > text_rect.width():
            display_text = fm.elidedText(display_text, Qt.TextElideMode.ElideMiddle, text_rect.width())
            spans = self._match_spans(display_text, col, term, scope)
            total_w = fm.horizontalAdvance(display_text)

        align = opt.displayAlignment
        if align & Qt.AlignmentFlag.AlignHCenter:
            x = text_rect.x() + max(0, (text_rect.width() - total_w) // 2)
        elif align & Qt.AlignmentFlag.AlignRight and not (align & Qt.AlignmentFlag.AlignLeft):
            x = text_rect.right() - total_w
        else:
            x = text_rect.x()
        y_baseline = text_rect.y() + (text_rect.height() + fm.ascent() - fm.descent()) // 2

        cursor = 0
        for s, e in spans:
            if s > cursor:
                seg = display_text[cursor:s]
                painter.setPen(normal_color)
                painter.drawText(x, y_baseline, seg)
                x += fm.horizontalAdvance(seg)
            hl = display_text[s:e]
            hl_w = fm.horizontalAdvance(hl)
            pill = QRect(x - 2, text_rect.y() + 5, hl_w + 4, max(14, text_rect.height() - 10))
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setBrush(self._PILL_BG)
            painter.setPen(QPen(self._PILL_BORDER, 1))
            painter.drawRoundedRect(pill, 4, 4)
            painter.setPen(self._HL_FG)
            bold_font = QFont(opt.font)
            bold_font.setBold(True)
            painter.setFont(bold_font)
            painter.drawText(x, y_baseline, hl)
            painter.setFont(opt.font)
            x += hl_w
            cursor = e
        if cursor < len(display_text):
            painter.setPen(normal_color)
            painter.drawText(x, y_baseline, display_text[cursor:])
        painter.restore()


def make_table():
    table = QTableWidget(0, 4)
    table.setHorizontalHeaderLabels(HOTKEY_COLUMNS)
    table.setItemDelegate(SearchHighlightDelegate(table))
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(38)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setAlternatingRowColors(True)
    table.setWordWrap(False)
    table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
    table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    header = table.horizontalHeader()
    header.setMinimumHeight(38)
    header.setStretchLastSection(False)
    header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
    header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
    header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
    header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
    return table


def apply_search(
    table: QTableWidget,
    term: str,
    scope: str = "all",
    kind_filter: str = "all",
) -> tuple[int, int]:
    term = (term or "").strip().lower()
    total = table.rowCount()
    shown = 0
    for row in range(total):
        key_item = table.item(row, 0)
        meta = key_item.data(Qt.ItemDataRole.UserRole + 1) if key_item else None

        kind_ok = True
        if kind_filter != "all" and isinstance(meta, dict):
            if kind_filter == "missing":
                kind_ok = bool(meta.get("missing"))
            elif kind_filter == "shadowed":
                kind_ok = bool(meta.get("shadowed"))
            else:
                kind_ok = meta.get("kind") == kind_filter

        term_ok = term == ""
        if kind_ok and not term_ok:
            if isinstance(meta, dict):
                if scope == "key":
                    term_ok = _match_key_query(meta, term)
                elif scope == "window":
                    term_ok = term in meta["cond_blob"]
                elif scope == "action":
                    term_ok = term in meta["action_blob"]
                elif scope == "content":
                    term_ok = (term in meta["action_blob"]) or (
                        bool(meta["script_path"])
                        and term in read_script_cached(meta["script_path"])
                    )
                else:
                    term_ok = (
                        _match_key_query(meta, term)
                        or term in meta["cond_blob"]
                        or term in meta["action_blob"]
                        or (
                            bool(meta["script_path"])
                            and term in read_script_cached(meta["script_path"])
                        )
                    )
            else:
                for col in range(table.columnCount()):
                    item = table.item(row, col)
                    if item and term in item.text().lower():
                        term_ok = True
                        break

        visible = kind_ok and term_ok
        if visible:
            shown += 1
        table.setRowHidden(row, not visible)
    table.setProperty("search_term", term)
    table.setProperty("search_scope", scope)
    table.viewport().update()
    return shown, total


class HotkeySearchBar(QFrame):
    """شريط بحث وفلاتر بأسلوب Cursor Studio مع كبسولات تصنيف فورية والتقاط اختصار مباشر."""

    changed = Signal()
    _NORMAL_PLACEHOLDER = "ابحث بمفتاح، اسم، نافذة، أو محتوى…"
    _CAPTURE_PLACEHOLDER = "اضغط الاختصار المطلوب البحث عنه (مثلاً Flx + C) — كل اختصارات Flx معطّلة مؤقتًا…"
    _KIND_SPECS = (
        ("all", "كل الأنواع", "sky"),
        ("simple", "بسيط (Flx)", "sky"),
        ("advanced", "سكربت متقدّم", "pink"),
        ("noflx", "بدون Flx", "purple"),
        ("shadowed", "مكررة / مظلّلة", "amber"),
        ("missing", "ملفات ناقصة", "rose"),
    )

    def __init__(self, on_refresh=None, base_key_fn=None, parent=None):
        super().__init__(parent)
        self.setObjectName("SearchBarCard")
        self._base_key_fn = base_key_fn or (lambda: "SC056")
        self._capturing = False
        self._suspended_flx = False
        self._hook = None
        self._hook_cb = None
        self._hook_queue = deque()
        self._held_mods = {"flx": False, "ctrl": False, "shift": False, "alt": False, "win": False}
        self._phys_flx = False
        self._had_main_key = False
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(15)
        self._poll_timer.timeout.connect(self._poll_capture_queue)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 10)
        outer.setSpacing(8)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)

        self.edit = make_search_field(self._NORMAL_PLACEHOLDER)
        self.edit.textChanged.connect(lambda _t: self.changed.emit())
        self.edit.installEventFilter(self)
        row.addWidget(self.edit, 3)

        self.capture_btn = QPushButton(" التقاط الاختصار")
        self.capture_btn.setObjectName("CaptureSearchBtn")
        self.capture_btn.setCheckable(True)
        self.capture_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.capture_btn.setIcon(svg_icon("detect", "#9ba6bc", 15))
        self.capture_btn.setIconSize(QSize(15, 15))
        self.capture_btn.setToolTip(
            "عند تفعيل هذا الخيار والنقر داخل حقل البحث تتعطّل اختصارات Flx مؤقتًا، وتُكتب الأزرار التي تضغطها كاختصار للبحث"
        )
        self.capture_btn.toggled.connect(self._on_capture_toggled)
        row.addWidget(self.capture_btn)

        self.scope_combo = QComboBox()
        self.scope_combo.setMinimumWidth(148)
        self.scope_combo.setToolTip("اختر مكان البحث بدقة")
        for code, label in (
            ("all", "نطاق: الكل"),
            ("key", "نطاق: الاختصار والمفتاح"),
            ("action", "نطاق: الاسم والإجراء"),
            ("content", "نطاق: محتوى السكربت (.ahk)"),
            ("window", "نطاق: النافذة النشطة"),
        ):
            self.scope_combo.addItem(label, code)
        self.scope_combo.currentIndexChanged.connect(lambda _i: self.changed.emit())
        row.addWidget(self.scope_combo)

        self.kind_combo = QComboBox()
        self.kind_combo.setVisible(False)
        for code, label, _acc in self._KIND_SPECS:
            self.kind_combo.addItem(label, code)

        self.count_lbl = QLabel("0")
        self.count_lbl.setObjectName("SearchCountBadge")
        self.count_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(self.count_lbl)

        if on_refresh is not None:
            refresh_btn = make_button(
                "تحديث (F5)",
                "refresh",
                tooltip="إعادة قراءة الإعدادات من القرص ومزامنة الجدول",
            )
            refresh_btn.clicked.connect(on_refresh)
            row.addWidget(refresh_btn)

        outer.addLayout(row)

        # صف كبسولات التصفية السريعة (Cursor Studio Choice Pills)
        pills_row = QHBoxLayout()
        pills_row.setContentsMargins(0, 0, 0, 0)
        pills_row.setSpacing(6)
        self._kind_group = QButtonGroup(self)
        self._kind_group.setExclusive(True)
        self._kind_pills: dict[str, QPushButton] = {}
        for idx, (code, label, acc) in enumerate(self._KIND_SPECS):
            pill = QPushButton(label)
            pill.setObjectName("ChoicePill")
            pill.setProperty("accent", acc)
            pill.setCheckable(True)
            pill.setCursor(Qt.CursorShape.PointingHandCursor)
            if idx == 0:
                pill.setChecked(True)
            pill.clicked.connect(lambda _=False, i=idx: self.kind_combo.setCurrentIndex(i))
            self._kind_group.addButton(pill, idx)
            self._kind_pills[code] = pill
            pills_row.addWidget(pill)
        pills_row.addStretch(1)
        outer.addLayout(pills_row)

        self.kind_combo.currentIndexChanged.connect(self._on_kind_combo_changed)

        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._stop_capture)

    def _on_kind_combo_changed(self, idx: int) -> None:
        btn = self._kind_group.button(idx)
        if btn is not None and not btn.isChecked():
            btn.setChecked(True)
        self.changed.emit()

    def set_kind_filter(self, code: str) -> None:
        idx = self.kind_combo.findData(code)
        if idx >= 0:
            self.kind_combo.setCurrentIndex(idx)

    def _refresh_edit_visual(self) -> None:
        self.edit.setProperty("capturing", "true" if self._capturing else "false")
        self.edit.style().unpolish(self.edit)
        self.edit.style().polish(self.edit)
        self.edit.update()

    def _on_capture_toggled(self, checked: bool) -> None:
        self.capture_btn.setIcon(
            svg_icon("detect", "#ffffff" if checked else "#9ba6bc", 15)
        )
        if checked:
            key_idx = self.scope_combo.findData("key")
            if key_idx >= 0 and self.scope_combo.currentIndex() != key_idx:
                self.scope_combo.setCurrentIndex(key_idx)
            self.edit.setPlaceholderText(self._CAPTURE_PLACEHOLDER)
            self.edit.setFocus(Qt.FocusReason.OtherFocusReason)
            if self.edit.hasFocus() or self.testAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen):
                self._start_capture()
        else:
            self.edit.setPlaceholderText(self._NORMAL_PLACEHOLDER)
            self._stop_capture()

    def _start_capture(self) -> None:
        if self._capturing:
            return
        self._capturing = True
        self._held_mods = {"flx": False, "ctrl": False, "shift": False, "alt": False, "win": False}
        self._phys_flx = False
        self._had_main_key = False
        self._hook_queue.clear()
        self._refresh_edit_visual()
        if not self.testAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen):
            self._suspended_flx = post_suspend(True)
            self._install_hook()
            self._poll_timer.start()

    def _stop_capture(self) -> None:
        was_capturing = self._capturing
        self._capturing = False
        if self._poll_timer.isActive():
            self._poll_timer.stop()
        if self._hook is not None:
            with contextlib.suppress(OSError, ctypes.ArgumentError):
                _user32.UnhookWindowsHookEx(self._hook)
            self._hook = None
        self._hook_cb = None
        self._hook_queue.clear()
        if self._suspended_flx or was_capturing:
            post_suspend(False)
            self._suspended_flx = False
        if was_capturing:
            self._refresh_edit_visual()

    def _install_hook(self) -> None:
        if self._hook is not None or not self.isVisible():
            return

        def low_level_proc(n_code, w_param, l_param):
            if n_code >= 0 and l_param and self._capturing and self.edit.hasFocus():
                kb = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                vk = int(kb.vkCode)
                scan_code = int(kb.scanCode)
                extended = bool(kb.flags & LLKHF_EXTENDED)
                if w_param in (WM_KEYDOWN, WM_SYSKEYDOWN):
                    self._hook_queue.append((True, vk, scan_code, extended))
                    if vk != 0xE7:
                        return 1
                elif w_param in (WM_KEYUP, WM_SYSKEYUP):
                    self._hook_queue.append((False, vk, scan_code, extended))
                    if vk != 0xE7:
                        return 1
            return _user32.CallNextHookEx(self._hook, n_code, w_param, l_param)

        self._hook_cb = HOOKPROC(low_level_proc)
        self._hook = _user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._hook_cb, 0, 0) or None

    def _format_captured_query(self, key_token: str = "") -> str:
        parts = []
        for mod_key, label in (
            ("flx", "Flx"),
            ("ctrl", "Ctrl"),
            ("shift", "Shift"),
            ("alt", "Alt"),
            ("win", "Win"),
        ):
            if self._held_mods.get(mod_key):
                parts.append(label)
        if key_token:
            parts.append(key_token)
        return " + ".join(parts)

    def _process_captured_event(self, is_down: bool, vk: int, sc: int, ext: bool) -> None:
        if vk == 0xE7 or vk in (0x01, 0x02):
            return
        code = event_to_physical_code(vk, sc, ext)
        base_code = normalize_base_code(self._base_key_fn())
        if is_down:
            if vk in MODIFIER_VK_MAP:
                self._held_mods[MODIFIER_VK_MAP[vk]] = True
                return
            if base_code and code.upper() == base_code:
                self._phys_flx = True
                self._held_mods["flx"] = True
                return
            self._had_main_key = True
            token = describe_physical_key(code, vk)
            if not token or len(token) > 16:
                token = code
            query = self._format_captured_query(token)
            if query:
                self.edit.setText(query)
            return

        # تحرير المفتاح
        if vk in MODIFIER_VK_MAP:
            mod = MODIFIER_VK_MAP[vk]
            if not self._had_main_key and any(self._held_mods.values()):
                self.edit.setText(self._format_captured_query(""))
            self._held_mods[mod] = False
            if not any(self._held_mods.values()):
                self._had_main_key = False
            return
        if base_code and code.upper() == base_code:
            if not self._had_main_key and any(self._held_mods.values()):
                self.edit.setText(self._format_captured_query(""))
            self._phys_flx = False
            self._held_mods["flx"] = False
            if not any(self._held_mods.values()):
                self._had_main_key = False

    def _poll_capture_queue(self) -> None:
        if not self._capturing:
            return
        while self._hook_queue:
            is_down, vk, sc, ext = self._hook_queue.popleft()
            self._process_captured_event(is_down, vk, sc, ext)

    def eventFilter(self, obj, event):
        if obj is self.edit:
            et = event.type()
            if et == QEvent.Type.FocusIn and self.capture_btn.isChecked():
                self._start_capture()
            elif et == QEvent.Type.FocusOut:
                self._stop_capture()
            elif self._capturing and et in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress):
                event.accept()
                return True
        return super().eventFilter(obj, event)

    def hideEvent(self, event) -> None:
        self._stop_capture()
        super().hideEvent(event)

    def apply_to(self, table: QTableWidget) -> tuple[int, int]:
        scope = self.scope_combo.currentData() or "all"
        kind_filter = self.kind_combo.currentData() or "all"
        shown, total = apply_search(table, self.edit.text(), scope=scope, kind_filter=kind_filter)
        is_filtered = bool(self.edit.text().strip()) or kind_filter != "all"
        self.count_lbl.setText(
            f"{shown} / {total} نتيجة" if is_filtered else f"{total} اختصار"
        )
        return shown, total


def entry_from_row(table: QTableWidget, row: int):
    if row < 0:
        return None
    item = table.item(row, 0)
    if not item:
        return None
    kind, fullkey = item.data(Qt.ItemDataRole.UserRole)
    item_action = table.item(row, 2)
    raw_action = item_action.data(Qt.ItemDataRole.UserRole) if item_action else None
    if not isinstance(raw_action, str):
        raw_action = (
            (item_action.text() if item_action else "")
            .lstrip("\u200e")
            .replace(MISSING_MARKER, "")
            .replace(SHADOWED_MARKER, "")
        )
    return HotkeyEntry(kind, fullkey, raw_action)


def selected_entry(table: QTableWidget):
    return entry_from_row(table, table.currentRow())


# ------------------------------------------------------------------ حالة الفراغ + قائمة السياق


def attach_empty_state(
    view, empty_text="لا يوجد شيء هنا بعد", filtered_text="لا نتائج مطابقة للبحث"
):
    """يعرض رسالة وسط الجدول/القائمة عند الفراغ أو عدم وجود نتائج بحث."""
    lbl = QLabel(empty_text, view.viewport())
    lbl.setObjectName("EmptyState")
    lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    lbl.hide()

    def reposition():
        vp = view.viewport()
        lbl.setGeometry(0, 0, vp.width(), vp.height())

    def update():
        if isinstance(view, QTableWidget):
            total = view.rowCount()
            visible = sum(1 for r in range(total) if not view.isRowHidden(r))
        else:
            total = view.count()
            visible = total
        if total == 0:
            lbl.setText(empty_text)
            lbl.show()
        elif visible == 0:
            lbl.setText(filtered_text)
            lbl.show()
        else:
            lbl.hide()
        reposition()

    class _ResizeFilter(QObject):
        def eventFilter(self, obj, event):
            if event.type() == QEvent.Type.Resize:
                reposition()
            return False

    view.installEventFilter(_ResizeFilter(view))
    view._update_empty_state = update
    return update


def find_script_file_conflict(cfg, script_path_rel, exclude_fullkey):
    """يفحص تعارض اسم ملف السكربت مع أي اختصار آخر بغض النظر عن السوابق أو المعاملات."""
    target_norm = _norm_script_ref(script_path_rel)
    if not target_norm:
        return None
    excl = (exclude_fullkey or "").lower()
    for hk in cfg.iter_hotkeys():
        if hk.fullkey.lower() == excl:
            continue
        existing_path = hk.resolved_script_path(BASE_DIR)
        if existing_path and os.path.normcase(os.path.normpath(existing_path)) == target_norm:
            return hk
    return None


def _norm_script_ref(script_path_rel):
    target = _extract_ahk_script_target(script_path_rel) or (script_path_rel or "").strip()
    if not target:
        return ""
    norm = target.replace("/", "\\")
    if norm.startswith("\\") or (len(norm) > 1 and norm[1] == ":"):
        return os.path.normcase(os.path.normpath(norm))
    if "\\" not in norm:
        return os.path.normcase(os.path.normpath(os.path.join(SCRIPTS_DIR, norm)))
    return os.path.normcase(os.path.normpath(os.path.join(BASE_DIR, norm)))


def delete_entries(ctx, entries):
    """حذف مجموعة اختصارات مع تأكيد واحد ونسخة احتياطية تلقائية."""
    entries = [e for e in entries if e]
    if not entries:
        return False
    names = "\n".join(display_key(e.key) for e in entries[:6])
    if len(entries) > 6:
        names += "\n…"
    ans = QMessageBox.question(
        ctx,
        "تأكيد الحذف",
        f"سيُزال {len(entries)} اختصارًا نهائيًا من الإعدادات:\n{names}\n"
        "(تُحفظ نسخة احتياطية قبل التعديل)",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
    )
    if ans != QMessageBox.StandardButton.Yes:
        return False
    cfg = ctx.config()
    try:
        for entry in entries:
            cfg.remove_hotkey(entry.kind, entry.fullkey)
        cfg.save()
    except OSError as exc:
        QMessageBox.critical(ctx, "خطأ", f"فشل الحفظ:\n{exc}")
        return False
    sent = post_reload()
    ctx.refresh_all()
    ctx.show_status(
        f"تم حذف {len(entries)} اختصارًا" + ("" if sent else " (المحرك غير مشغّل)")
    )
    return True


def show_hotkey_context_menu(parent, entry, on_edit, on_delete):
    """قائمة زر أيمن موحّدة بأيقونات SVG لصفوف الاختصارات."""
    if entry is None:
        return
    menu = QMenu(parent)
    act_edit = menu.addAction(svg_icon("edit", "#38bdf8", 15), "تعديل…")
    act_copy = menu.addAction(svg_icon("copy", "#aeb6c8", 15), "نسخ الإجراء")
    act_locate = None
    script_path = entry.resolved_script_path(BASE_DIR)
    if entry.is_script_action and script_path and os.path.exists(script_path):
        act_locate = menu.addAction(svg_icon("folder", "#aeb6c8", 15), "فتح موقع السكربت")
    menu.addSeparator()
    act_del = menu.addAction(svg_icon("trash", "#f87171", 15), "حذف")
    chosen = menu.exec(QCursor.pos())
    if chosen == act_edit:
        on_edit()
    elif chosen == act_copy:
        QApplication.clipboard().setText(entry.action)
    elif act_locate is not None and chosen == act_locate:
        subprocess.run(["explorer.exe", "/select,", script_path], check=False)
    elif chosen == act_del:
        on_delete()


# ------------------------------------------------------------------ الصفحة 1: الرئيسية


class HomePage(QWidget):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.setObjectName("PageBody")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 18)
        lay.setSpacing(12)

        add_quick = make_button(
            "اختصار جديد", "plus", "PrimaryButton", icon_color="#f0f4ff"
        )
        add_quick.setToolTip("انتقال سريع لإضافة اختصار جديد (Ctrl+N)")
        add_quick.clicked.connect(lambda: self.ctx.goto_page(1))

        lay.addWidget(
            build_page_header(
                "الرئيسية",
                "نظرة مباشرة على اختصاراتك وحالة النظام — نقرة مزدوجة للتعديل أو زر أيمن للمزيد",
                "home",
                add_quick,
            )
        )

        # 5 بطاقات مؤشرات مستقلة تفاعلية بأسلوب Cursor Studio
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        self.stat_total = StatCard(
            "إجمالي الاختصارات",
            "layers",
            accent="sky",
            on_click=self._reset_quick_filter,
            tooltip="انقر لعرض جميع الاختصارات وإلغاء التصفية",
        )
        self.stat_advanced = StatCard(
            "سكربتات متقدمة",
            "code",
            accent="pink",
            on_click=lambda: self.search_bar.set_kind_filter("advanced"),
            tooltip="انقر لتصفية السكربتات المتقدمة فقط",
        )
        self.stat_files = StatCard(
            "ملفات Scripts",
            "folder",
            accent="cobalt",
            on_click=lambda: self.ctx.goto_page(2),
            tooltip="انتقال لصفحة الإدارة وفحص السكربتات",
        )
        self.stat_basekey = StatCard(
            "زر Flx",
            "hotkey",
            mono=True,
            accent="amber",
            on_click=lambda: self.ctx.goto_page(4),
            tooltip="انقر لتغيير المفتاح الأساسي من الإعدادات",
        )
        self.stat_secure = StatCard(
            "وضع التسريع",
            "security",
            accent="emerald",
            on_click=lambda: self.ctx.goto_page(5),
            tooltip="انقر لفتح إعدادات الأمان ووضع التسريع",
        )
        for card in (
            self.stat_total,
            self.stat_advanced,
            self.stat_files,
            self.stat_basekey,
            self.stat_secure,
        ):
            row.addWidget(card, 1)
        lay.addLayout(row)

        self.search_bar = HotkeySearchBar(
            on_refresh=self.refresh,
            base_key_fn=lambda: self.ctx.config().get_base_hotkey(),
        )
        self.search = self.search_bar.edit
        self.search_bar.changed.connect(self._filter)
        lay.addWidget(self.search_bar)

        self.table = make_table()
        self.table.doubleClicked.connect(self._edit_selected)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        lay.addWidget(self.table, 1)

        self._empty = attach_empty_state(self.table)
        delete_shortcut = QShortcut(QKeySequence.StandardKey.Delete, self.table)
        delete_shortcut.activated.connect(self._delete_selected)

    def _reset_quick_filter(self):
        self.search_bar.edit.clear()
        self.search_bar.set_kind_filter("all")

    def _filter(self, *_):
        self.search_bar.apply_to(self.table)
        self._empty()

    def refresh(self):
        cfg = self.ctx.config()
        entries = list(cfg.iter_hotkeys())
        fill_table(self.table, entries)
        self.search_bar.apply_to(self.table)
        self._empty()
        self.stat_total.set_value(len(entries))
        self.stat_advanced.set_value(sum(1 for e in entries if e.kind == "advanced"))
        self.stat_files.set_value(len(glob.glob(os.path.join(SCRIPTS_DIR, "*.ahk"))))
        self.stat_basekey.set_value(cfg.get_base_hotkey())
        settings = cfg.get_settings()
        secure_on = settings.get("IsSecureMode", "0") in ("1", "true", "True")
        self.stat_secure.set_accent("emerald" if secure_on else "rose")
        self.stat_secure.set_value_object_name("StateOk" if secure_on else "StateBad")
        self.stat_secure.set_value("مفعّل" if secure_on else "متوقف")

    def _edit_selected(self):
        entry = selected_entry(self.table)
        if entry:
            self.ctx.open_edit_dialog(entry)

    def _delete_selected(self):
        entry = selected_entry(self.table)
        if entry and delete_entries(self.ctx, [entry]):
            self.refresh()

    def _context_menu(self, _pos):
        entry = selected_entry(self.table)
        show_hotkey_context_menu(
            self.table,
            entry,
            on_edit=self._edit_selected,
            on_delete=self._delete_selected,
        )


# ------------------------------------------------------------------ الصفحة 2: اختصار جديد


class AddPage(WindowPickMixin, QWidget):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.setAcceptDrops(True)
        self.setObjectName("PageBody")

        save_btn = make_button(
            "إضافة الاختصار", "plus", "PrimaryButton", icon_color="#f0f4ff"
        )
        save_btn.clicked.connect(self._save)
        clear_btn = make_button("تفريغ الحقول", "reset", "GhostButton")
        clear_btn.clicked.connect(self._clear)
        outer = build_pinned_scroll_layout(self, [save_btn, clear_btn])

        self.preview_pill = ShortcutPreviewBar()
        self.preview_pill.setToolTip("معاينة فورية لتركيبة الاختصار")

        outer.addWidget(
            build_page_header(
                "اختصار جديد",
                "إنشاء أي اختصار (تطبيق، ملف، نص، أو سكربت AHK) من نموذج واحد منظم",
                "hotkey",
                self.preview_pill,
            )
        )

        # البطاقة الأولى: تعريف المفتاح والنافذة
        key_card = PanelCard("تعريف المفتاح وشروط التشغيل", "detect")
        form = QGridLayout()
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(11)
        form.setColumnStretch(1, 1)

        form.addWidget(make_field_label("المفتاح:"), 0, 0)
        self.key_edit = QLineEdit()
        self.key_edit.setPlaceholderText("مثال: T  أو  =  أو  Numpad1")
        self.key_edit.textChanged.connect(
            lambda: (self._mark_invalid(self.key_edit, False), self._update_preview())
        )
        form.addWidget(self.key_edit, 0, 1)
        detect_btn = make_button(
            "اكتشاف",
            "detect",
            tooltip="اضغط هنا ثم اضغط الاختصار كاملًا (مثل Ctrl+Shift+L) أو أي زر لرصده برمزه الفيزيائي الدقيق (SC)",
        )
        detect_btn.clicked.connect(self._detect_key)
        form.addWidget(detect_btn, 0, 2)

        form.addWidget(make_field_label("المعدّلات:"), 1, 0)
        mods_lay, checks = make_modifier_bar(self._update_preview)
        self.chk_flx, self.chk_ctrl, self.chk_shift, self.chk_alt, self.chk_win = checks
        self.chk_flx.setChecked(True)
        form.addLayout(mods_lay, 1, 1, 1, 2)

        self.cond_edit = QLineEdit()
        self.cond_edit.setPlaceholderText(
            "اتركه فارغًا ليعمل في كل النوافذ — مثال: ahk_exe chrome.exe"
        )
        self.cond_app_btn = add_window_condition_row(
            form,
            2,
            self,
            self.cond_edit,
            pick_tooltip="اختر نافذة بالماوس ليعمل الاختصار داخلها فقط",
        )

        key_card.body.addLayout(form)
        outer.addWidget(key_card)

        # البطاقة الثانية: نوع الإجراء وتفاصيله (تلتف تلقائيًا بدون أي فراغ!)
        action_card = PanelCard("نوع الإجراء وتفاصيله", "play")
        type_row = QGridLayout()
        type_row.setHorizontalSpacing(12)
        type_row.setColumnStretch(1, 1)
        type_row.addWidget(make_field_label("نوع الاختصار:"), 0, 0)
        self.type_combo = QComboBox()
        populate_action_combo(self.type_combo)
        type_row.addWidget(self.type_combo, 0, 1)
        action_card.body.addLayout(type_row)

        self.fields = AdaptiveStackedWidget()
        self.path_edits = {}
        hints = {
            "app": ("مسار البرنامج التنفيذي (.exe):", "مثال: C:\\Program Files\\App\\app.exe"),
            "file": ("مسار الملف المراد فتحه:", "اختر أي مستند أو صورة أو أداة لفتحها مباشرة"),
            "folder": ("مسار المجلد المستهدف:", "اختر مجلدًا لفتحه بضغطة واحدة"),
            "send_keys": (
                "الأزرار أو الاختصار المراد إرساله عند التنفيذ:",
                "مثال: ^c أو !{Tab} أو {Enter} أو / — أو اضغط «اكتشاف»",
            ),
            "manual": (
                "أمر Run أو تعليمة AHK مباشرة:",
                "مثال: explorer.exe shell:appsFolder\\...",
            ),
            "text": (
                "النص المراد إرساله عند الضغط:",
                "اكتب النص المطلوب لصقه أو كتابته تلقائيًا",
            ),
        }
        browse_supported = {"app", "file", "folder"}
        for code, _label, _icon in ACTION_TYPES:
            page = QWidget()
            pl = QVBoxLayout(page)
            pl.setContentsMargins(0, 4, 0, 2)
            pl.setSpacing(7)
            if code == "script_existing":
                pl.addWidget(make_field_label("اختر السكربت من مجلد Scripts:"))
                self.script_combo = QComboBox()
                self.script_combo.addItems(list_scripts())
                self.script_combo.currentTextChanged.connect(self._update_script_preview)
                pl.addWidget(self.script_combo)
                self.script_preview_lbl = QLabel("")
                self.script_preview_lbl.setObjectName("ScriptSnippetBox")
                self.script_preview_lbl.setWordWrap(True)
                self.script_preview_lbl.setAlignment(ALIGN_RTL)
                pl.addWidget(self.script_preview_lbl)
            elif code == "script_code":
                pl.addWidget(make_field_label("اسم السكربت الجديد (اختياري):"))
                self.script_name_edit = QLineEdit()
                self.script_name_edit.setPlaceholderText(
                    "اسم الملف بدون .ahk — يُترك فارغًا ليُؤخذ من المفتاح"
                )
                pl.addWidget(self.script_name_edit)
                pl.addWidget(make_field_label("كود AutoHotkey v1:"))
                self.code_edit = QPlainTextEdit()
                self.code_edit.setMinimumHeight(140)
                self.code_edit.setPlaceholderText(
                    "ألصق كود AutoHotkey هنا…\n"
                    "تنبيه: السكربت يُنفذ تسلسليًا بدون Hotkeys داخليّة، "
                    "وينتهي بـ ExitApp."
                )
                pl.addWidget(self.code_edit)
            else:
                hint_label, ph = hints[code]
                pl.addWidget(make_field_label(hint_label))
                row = QHBoxLayout()
                row.setSpacing(10)
                edit = QLineEdit()
                edit.setPlaceholderText(ph)
                row.addWidget(edit, 1)
                if code == "app":
                    pick_app_btn = make_button(
                        "اختيار تطبيق…",
                        "app",
                        tooltip="استعراض التطبيقات المثبّتة، المفتوحة الآن، وتطبيقات متجر ويندوز",
                    )
                    pick_app_btn.clicked.connect(
                        lambda _=False, e=edit: self._pick_app_for(e)
                    )
                    row.addWidget(pick_app_btn)
                if code == "send_keys":
                    detect_send_btn = make_button(
                        "اكتشاف",
                        "detect",
                        tooltip="التقط الزر أو الاختصار (مثل Ctrl+C أو /) ليكتب الحرف/المفتاح الفعلي لـ Send بدل رمز SC",
                    )
                    row.addWidget(detect_send_btn)
                if code in browse_supported:
                    btn = make_button("تصفح…", "folder")
                    btn.clicked.connect(lambda _=False, c=code, e=edit: self._browse(c, e))
                    row.addWidget(btn)
                self.path_edits[code] = edit
                pl.addLayout(row)
                if code == "send_keys":
                    self.chk_append_send = QCheckBox("إلحاق بالتسلسل الحالي بدل الاستبدال")
                    self.chk_append_send.setToolTip(
                        "فعّله لبناء سلسلة ضغطات متتالية مثل ^c{Tab}^v"
                    )
                    detect_send_btn.clicked.connect(
                        lambda _=False, e=edit: self._detect_send_keys_for(e)
                    )
                    pl.addWidget(self.chk_append_send)
                pl.addStretch(1)
            self.fields.addWidget(page)
        action_card.body.addWidget(self.fields)

        self.script_opts_group = QGroupBox("خيارات السكربت المتقدم")
        so = QVBoxLayout(self.script_opts_group)
        so.setSpacing(8)
        self.chk_admin = QCheckBox("تشغيل بصلاحيات المسؤول (بدون طلب UAC)")
        self.chk_admin.setToolTip(
            "يعمل فقط إذا شغّلت Flx.exe كمسؤول — لن يظهر طلب UAC عند كل استخدام."
        )
        so.addWidget(self.chk_admin)
        so.addWidget(make_field_label("مجلد العمل (اختياري):"))
        wd_row = QHBoxLayout()
        wd_row.setSpacing(10)
        self.workdir_edit = QLineEdit()
        self.workdir_edit.setPlaceholderText("اتركه فارغًا لمجلد Scripts")
        browse_wd = make_button("تصفح…", "folder")
        browse_wd.clicked.connect(self._browse_workdir)
        wd_row.addWidget(self.workdir_edit, 1)
        wd_row.addWidget(browse_wd)
        so.addLayout(wd_row)
        self.script_opts_group.setVisible(False)
        action_card.body.addWidget(self.script_opts_group)

        outer.addWidget(action_card)

        drop_bar = QFrame()
        drop_bar.setObjectName("DropBanner")
        dl = QHBoxLayout(drop_bar)
        dl.setContentsMargins(14, 9, 14, 9)
        dl.setSpacing(10)
        di = QLabel()
        di.setFixedSize(18, 18)
        di.setAlignment(Qt.AlignmentFlag.AlignCenter)
        di.setPixmap(svg_pixmap("drag_drop", "#7f879c", 16))
        dt = QLabel("تلميح: اسحب أي ملف .exe أو .ahk أو مجلد وأفلته هنا لتعبئة الحقول تلقائيًا.")
        dt.setObjectName("DropBannerText")
        dt.setAlignment(ALIGN_RTL)
        dl.addWidget(di)
        dl.addWidget(dt, 1)
        outer.addWidget(drop_bar)
        outer.addStretch(1)

        self.type_combo.currentIndexChanged.connect(self._on_type_changed)
        self._update_preview()
        self._update_script_preview(self.script_combo.currentText())

    def _update_preview(self, *_):
        self.preview_pill.set_combo(
            self.chk_flx.isChecked(),
            self.chk_ctrl.isChecked(),
            self.chk_shift.isChecked(),
            self.chk_alt.isChecked(),
            self.chk_win.isChecked(),
            self.key_edit.text(),
        )

    def _pick_app_for(self, edit: QLineEdit):
        target = AppPickerDialog.pick(self)
        if target:
            edit.setText(target)

    def _detect_send_keys_for(self, edit: QLineEdit):
        combo = KeyDetectDialog.detect_send_keys(self)
        if not combo:
            return
        if getattr(self, "chk_append_send", None) is not None and self.chk_append_send.isChecked():
            edit.setText(edit.text() + combo)
        else:
            edit.setText(combo)

    def _update_script_preview(self, name: str):
        clean = (name or "").strip()
        if not clean:
            self.script_preview_lbl.setText("لا توجد سكربتات في مجلد Scripts.")
            return
        path = os.path.join(SCRIPTS_DIR, f"{clean}.ahk")
        if not os.path.exists(path):
            self.script_preview_lbl.setText(f"الملف غير موجود: {path}")
            return
        try:
            with open(path, encoding="utf-8-sig", errors="replace") as f:
                lines = [ln.strip() for ln in f.read().splitlines() if ln.strip()]
            snippet = "\n".join(lines[:4]) if lines else "(ملف فارغ)"
            if len(lines) > 4:
                snippet += f"\n… (+{len(lines) - 4} سطر)"
            self.script_preview_lbl.setText(snippet)
        except OSError:
            self.script_preview_lbl.setText(path)

    def _browse(self, code, edit):
        if code == "app":
            path, _ = QFileDialog.getOpenFileName(
                self, "اختر تطبيقًا", "", "Executable Files (*.exe);;All Files (*.*)"
            )
        elif code == "file":
            path, _ = QFileDialog.getOpenFileName(self, "اختر ملفًا", "", "All Files (*.*)")
        elif code == "folder":
            path = QFileDialog.getExistingDirectory(self, "اختر مجلدًا")
        else:
            return
        if path:
            edit.setText(path)

    def _detect_key(self):
        run_chord_detect(
            self,
            self.key_edit,
            self.chk_flx,
            self.chk_ctrl,
            self.chk_shift,
            self.chk_alt,
            self.chk_win,
            base_key=self.ctx.config().get_base_hotkey(),
        )

    def _on_type_changed(self, idx):
        self.fields.setCurrentIndex(idx)
        code = ACTION_TYPES[idx][0]
        self.script_opts_group.setVisible(code in ("script_existing", "script_code"))

    def _browse_workdir(self):
        path = QFileDialog.getExistingDirectory(self, "اختر مجلد العمل")
        if path:
            self.workdir_edit.setText(path)

    def _drag_acceptable(self, urls):
        return any(
            u.toLocalFile().lower().endswith((".exe", ".ahk"))
            or os.path.isdir(u.toLocalFile())
            for u in urls
        )

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and self._drag_acceptable(event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            lower = path.lower()
            if lower.endswith(".exe"):
                self.type_combo.setCurrentIndex(TYPE_INDEX["app"])
                self.path_edits["app"].setText(path)
            elif lower.endswith(".ahk"):
                self.type_combo.setCurrentIndex(TYPE_INDEX["script_code"])
                try:
                    with open(path, encoding="utf-8-sig", errors="replace") as f:
                        self.code_edit.setPlainText(f.read())
                except OSError:
                    pass
                name = os.path.splitext(os.path.basename(path))[0]
                self.script_name_edit.setText(
                    "" if os.path.dirname(path) == SCRIPTS_DIR else name
                )
            elif os.path.isdir(path):
                self.type_combo.setCurrentIndex(TYPE_INDEX["folder"])
                self.path_edits["folder"].setText(path)
            event.acceptProposedAction()
            return

    @staticmethod
    def _mark_invalid(widget, invalid):
        widget.setProperty("invalid", bool(invalid))
        style = widget.style()
        style.unpolish(widget)
        style.polish(widget)

    def _compose_common(self):
        key = self.key_edit.text().strip()
        if not key:
            raise ValueError("يرجى إدخال مفتاح.")
        prefix = (
            ("^" if self.chk_ctrl.isChecked() else "")
            + ("+" if self.chk_shift.isChecked() else "")
            + ("!" if self.chk_alt.isChecked() else "")
            + ("#" if self.chk_win.isChecked() else "")
        )
        return prefix + key, self.cond_edit.text().strip(), self.chk_flx.isChecked()

    def _resolve_script_payload(self, use_flx):
        name = self.script_combo.currentText().strip()
        if not name:
            raise ValueError("اختر سكربتًا من القائمة.")
        if not os.path.exists(os.path.join(SCRIPTS_DIR, name + ".ahk")):
            raise ValueError("السكربت غير موجود: " + name)
        return ("Scripts\\" + name + ".ahk") if use_flx else (name + ".ahk")

    def _save_new_code_script(self, key_for_default, content, exclude_fullkey, cfg):
        default = key_for_default or "new_script"
        name, ok = QInputDialog.getText(
            self, "اسم السكربت", "أدخل اسمًا للسكربت (بدون .ahk):", text=default
        )
        if not ok or not name.strip():
            return None
        name = name.strip()
        if not name.lower().endswith(".ahk"):
            name += ".ahk"
        clash = find_script_file_conflict(cfg, "Scripts\\" + name, exclude_fullkey)
        if clash:
            QMessageBox.warning(
                self,
                "خطأ",
                f"اسم السكربت مستخدم بالفعل لاختصار آخر:\n{clash.fullkey}",
            )
            return None
        path = os.path.join(SCRIPTS_DIR, name)
        try:
            with open(path, "w", encoding="utf-8-sig", newline="\r\n") as f:
                f.write(content.rstrip("\n") + "\n")
        except OSError as exc:
            QMessageBox.critical(self, "خطأ", f"فشل حفظ ملف السكربت:\n{exc}")
            return None
        return name

    def _save(self):
        cfg = self.ctx.config()
        try:
            prefixed_key, cond, use_flx = self._compose_common()
        except ValueError as exc:
            self._mark_invalid(self.key_edit, True)
            self.key_edit.setFocus()
            QMessageBox.warning(self, "خطأ", str(exc))
            return
        fullkey = join_fullkey(prefixed_key, cond)

        code, _label, _icon = ACTION_TYPES[self.type_combo.currentIndex()]
        target_kind = (
            ("advanced" if code in ("script_existing", "script_code") else "simple")
            if use_flx
            else "noflx"
        )
        conflict = cfg.find_conflict(fullkey, target_kind=target_kind)
        if conflict:
            ans = QMessageBox.question(
                self,
                "تحذير",
                f"المفتاح مستخدم بالفعل:\n{describe_conflict(conflict)}\nهل تريد استبداله؟",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return

        try:
            if code == "script_existing":
                rel = self._resolve_script_payload(use_flx)
                kind = "advanced" if use_flx else "noflx"
                action = rel
            elif code == "script_code":
                content = self.code_edit.toPlainText()
                if not content.strip():
                    raise ValueError("يرجى إدخال كود السكربت.")
                warn = v2_syntax_warning(content)
                if warn and not confirm_v2_code(self, warn):
                    return
                default_name = self.script_name_edit.text().strip() or strip_modifiers(
                    prefixed_key
                )
                name = self._save_new_code_script(default_name, content, fullkey, cfg)
                if not name:
                    return
                kind = "advanced" if use_flx else "noflx"
                action = ("Scripts\\" + name) if use_flx else name
            else:
                edit = self.path_edits[code]
                payload = edit.text().strip()
                if not payload:
                    raise ValueError("يرجى إدخال القيمة أو استخدام زر التصفح.")
                action = build_action(code, payload)
                kind = "simple" if use_flx else "noflx"
        except ValueError as exc:
            QMessageBox.warning(self, "خطأ", str(exc))
            return

        cfg.upsert_hotkey(kind, fullkey, action)
        if code in ("script_existing", "script_code"):
            cfg.set_script_options(
                fullkey,
                self.chk_admin.isChecked(),
                self.workdir_edit.text().strip(),
            )
        else:
            if not cfg.has_script_for_fullkey(fullkey):
                cfg.set_script_options(fullkey, False, "")
        try:
            cfg.save()
        except OSError as exc:
            QMessageBox.critical(self, "خطأ", f"فشل الحفظ:\n{exc}")
            return
        sent = post_reload()
        self.ctx.refresh_all()
        self._clear()
        self.ctx.show_status(
            "تمت إضافة الاختصار"
            + ("" if sent else " (المحرك غير مشغّل — ستُطبَّق عند تشغيله)")
        )

    def _clear(self):
        self.key_edit.clear()
        self.cond_edit.clear()
        for edit in self.path_edits.values():
            edit.clear()
        self.code_edit.clear()
        self.script_name_edit.clear()
        self.chk_flx.setChecked(True)
        self.chk_admin.setChecked(False)
        self.workdir_edit.clear()
        for chk in (self.chk_ctrl, self.chk_shift, self.chk_alt, self.chk_win):
            chk.setChecked(False)
        self._update_preview()


# ------------------------------------------------------------------ الصفحة 3: الإدارة


class ManagePage(QWidget):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.setObjectName("PageBody")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 22)
        lay.setSpacing(12)

        lay.addWidget(
            build_page_header(
                "إدارة الاختصارات",
                "تعديل وحذف الاختصارات، وتنظيف السكربتات اليتيمة — كل عمليات الحذف مؤكدة بنسخة احتياطية",
                "manage",
            )
        )

        self.search_bar = HotkeySearchBar(
            on_refresh=self.refresh,
            base_key_fn=lambda: self.ctx.config().get_base_hotkey(),
        )
        self.search = self.search_bar.edit
        self.search_bar.changed.connect(self._filter)
        lay.addWidget(self.search_bar)

        self.table = make_table()
        self.table.doubleClicked.connect(self._edit_selected)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        lay.addWidget(self.table, 1)

        btns = QHBoxLayout()
        btns.setSpacing(10)
        edit_btn = make_button(
            "تعديل المحدد",
            "edit",
            "PrimaryButton",
            icon_color="#f0f4ff",
            tooltip="نقرة مزدوجة على الصف تؤدي نفس الغرض",
        )
        edit_btn.clicked.connect(self._edit_selected)
        delete_btn = make_button(
            "حذف المحدد",
            "trash",
            "DangerButton",
            icon_color="#fca5a5",
            tooltip="يمكن تحديد عدة صفوف بـ Ctrl أو Shift ثم الحذف دفعة واحدة",
        )
        delete_btn.clicked.connect(self._delete_selected)
        btns.addWidget(edit_btn)
        btns.addWidget(delete_btn)
        btns.addStretch()
        lay.addLayout(btns)

        self.unused_group = QGroupBox("سكربتات غير مستخدمة في أي اختصار")
        ug_layout = QHBoxLayout(self.unused_group)
        ug_layout.setSpacing(12)
        self.unused_list = QListWidget()
        self.unused_list.setMaximumHeight(115)
        self.unused_list.setToolTip(
            "سكربتات في مجلد Scripts لا يشير إليها أي اختصار — مكتبة Gdip مستثناة دائمًا"
        )
        ug_layout.addWidget(self.unused_list, 1)
        ucol = QVBoxLayout()
        ucol.setSpacing(8)
        del_unused_btn = make_button(
            "حذف المحدد", "trash", "DangerButton", icon_color="#fca5a5"
        )
        del_unused_btn.clicked.connect(self._delete_unused)
        reload_unused_btn = make_button("تحديث القائمة", "refresh")
        reload_unused_btn.clicked.connect(self._refresh_unused)
        ucol.addWidget(del_unused_btn)
        ucol.addWidget(reload_unused_btn)
        ucol.addStretch()
        ug_layout.addLayout(ucol)
        lay.addWidget(self.unused_group)

        self._table_empty = attach_empty_state(self.table)
        self._unused_empty = attach_empty_state(
            self.unused_list,
            empty_text="لا سكربتات يتيمة — كلها مستخدمة",
            filtered_text="",
        )

    def _filter(self, *_):
        self.search_bar.apply_to(self.table)
        self._table_empty()

    def refresh(self):
        cfg = self.ctx.config()
        fill_table(self.table, list(cfg.iter_hotkeys()))
        self.search_bar.apply_to(self.table)
        self._table_empty()
        self._refresh_unused()

    def _refresh_unused(self):
        self.unused_list.clear()
        used = {os.path.normcase(p.replace("/", "\\")) for p in self.ctx.config().used_scripts()}
        for f in sorted(glob.glob(os.path.join(SCRIPTS_DIR, "*.ahk"))):
            name = os.path.basename(f)
            if name.lower() in INTERNAL_HELPER_SCRIPTS:
                continue
            rel = os.path.normcase("Scripts\\" + name)
            if rel not in used:
                item = QListWidgetItem(svg_icon("script", "#8e96aa", 14), name)
                item.setTextAlignment(
                    ALIGN_RTL
                )
                self.unused_list.addItem(item)
        count = self.unused_list.count()
        self.unused_group.setTitle(f"سكربتات غير مستخدمة ({count})")
        self._unused_empty()

    def _edit_selected(self):
        entry = selected_entry(self.table)
        if entry:
            self.ctx.open_edit_dialog(entry)

    def _selected_entries(self):
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        entries = [entry_from_row(self.table, row) for row in rows]
        return [e for e in entries if e is not None]

    def _delete_selected(self):
        if delete_entries(self.ctx, self._selected_entries()):
            self.refresh()

    def _context_menu(self, _pos):
        entry = selected_entry(self.table)
        show_hotkey_context_menu(
            self.table,
            entry,
            on_edit=self._edit_selected,
            on_delete=self._delete_selected,
        )

    def _delete_unused(self):
        items = self.unused_list.selectedItems()
        if not items:
            QMessageBox.information(self, "تنبيه", "حدد سكربتًا لحذفه أولًا.")
            return
        name = items[0].text()
        ans = QMessageBox.question(
            self,
            "تأكيد",
            f'سيُحذف السكربت "{name}" نهائيًا من القرص. متابعة؟',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        path = os.path.join(SCRIPTS_DIR, name)
        try:
            os.remove(path)
            self.ctx.show_status("تم حذف السكربت " + name)
        except OSError as exc:
            QMessageBox.critical(self, "خطأ", f"فشل الحذف:\n{exc}")
        self._refresh_unused()
        self.ctx.refresh_all()


# ------------------------------------------------------------------ الصفحة 4: الإعدادات


class SettingsPage(WindowPickMixin, QWidget):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.setObjectName("PageBody")
        save_btn = make_button(
            "حفظ الإعدادات", "save", "PrimaryButton", icon_color="#f0f4ff"
        )
        save_btn.clicked.connect(self._save)
        lay = build_pinned_scroll_layout(self, [save_btn])

        lay.addWidget(
            build_page_header(
                "الإعدادات",
                "تُطبَّق التغييرات فور الحفظ عبر إعادة تحميل المحرك تلقائيًا",
                "settings",
            )
        )

        # بطاقة المراقبة والمفتاح الأساسي
        paths_card = PanelCard("المراقبة والعمليات والمفتاح الأساسي", "sliders")
        form = QGridLayout()
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(10)
        form.setColumnStretch(1, 1)

        self.folder_rows = {}
        rows = [
            ("MonitoredFolders", "المجلدات المراقبة (بدون تفرعات):", "folder"),
            ("MonitoredFoldersWithSub", "المجلدات المراقبة (مع تفرعاتها):", "folder"),
            ("ExcludedFolders", "المجلدات المستثناة:", "folder"),
            ("ProcessNames", "العمليات المراقبة (افصل بفواصل):", "exe"),
        ]
        for r, (field_key, label, browse_kind) in enumerate(rows):
            form.addWidget(make_field_label(label), r, 0)
            edit = QLineEdit()
            self.folder_rows[field_key] = (edit, browse_kind)
            form.addWidget(edit, r, 1)
            btn = make_button(
                "إضافة",
                "plus",
                tooltip="يُضاف المسار إلى نهاية القائمة الحالية مفصولًا بفاصلة — "
                "وللاستبدال عدّل النص يدويًا",
            )
            btn.clicked.connect(lambda _=False, k=field_key: self._append_browse(k))
            form.addWidget(btn, r, 2)

        form.addWidget(make_field_label("فترة الفحص (بالميلي ثانية):"), len(rows), 0)
        self.interval_spin = QSpinBox()
        self.interval_spin.setLocale(
            QLocale(QLocale.Language.English, QLocale.Country.UnitedStates)
        )
        self.interval_spin.setRange(100, 600000)
        self.interval_spin.setSingleStep(100)
        self.interval_spin.setGroupSeparatorShown(True)
        self.interval_spin.setToolTip(
            "كل كم ميلي ثانية يفحص المحرك العمليات والمجلدات أثناء وضع التسريع"
        )
        form.addWidget(self.interval_spin, len(rows), 1)

        form.addWidget(make_field_label("زر Flx الأساسي (BaseKey):"), len(rows) + 1, 0)
        self.basekey_edit = QLineEdit()
        self.basekey_edit.setPlaceholderText("SC056")
        self.basekey_edit.setToolTip(
            "رمز المفتاح الفيزيائي مثل SC056 أو VK07 — "
            "يُستخدم كبادئة لكل الاختصارات مثل Flx+T"
        )
        base_detect = make_button("اكتشاف", "detect")
        base_detect.clicked.connect(self._detect_basekey)
        form.addWidget(self.basekey_edit, len(rows) + 1, 1)
        form.addWidget(base_detect, len(rows) + 1, 2)

        paths_card.body.addLayout(form)
        lay.addWidget(paths_card)

        # بطاقة الحزم والنسخ الاحتياطية
        maint_card = PanelCard("المشاركة والنسخ الاحتياطية وسجل النشاط", "save")

        share_row = QHBoxLayout()
        share_row.setSpacing(10)
        export_btn = make_button(
            "تصدير حزمة الاختصارات…",
            "export",
            tooltip="يصدّر الاختصارات فقط (بدون بيانات شخصية) كملف تشاركه",
        )
        export_btn.clicked.connect(self._export_pack)
        import_btn = make_button(
            "استيراد حزمة…",
            "import",
            tooltip="يضيف/يستبدل اختصارات من ملف حزمة استلمته",
        )
        import_btn.clicked.connect(self._import_pack)
        share_row.addWidget(export_btn, 1)
        share_row.addWidget(import_btn, 1)
        maint_card.body.addLayout(share_row)

        self.chk_notify = QCheckBox("إظهار إشعار عند تنفيذ أي اختصار")
        maint_card.body.addWidget(self.chk_notify)

        maint_card.body.addWidget(make_field_label("النسخ الاحتياطية المتاحة (للاسترجاع):"))
        self.backup_list = QListWidget()
        self.backup_list.setMaximumHeight(96)
        maint_card.body.addWidget(self.backup_list)

        brow = QHBoxLayout()
        brow.setSpacing(10)
        restore_btn = make_button(
            "استرجاع النسخة المحددة", "reset", "DangerButton", icon_color="#fca5a5"
        )
        restore_btn.clicked.connect(self._restore_backup)
        open_log_btn = make_button("فتح سجل النشاط", "log")
        open_log_btn.clicked.connect(self._open_log)
        refresh_bk_btn = make_button("تحديث", "refresh")
        refresh_bk_btn.clicked.connect(self._refresh_backups)
        brow.addWidget(restore_btn)
        brow.addWidget(open_log_btn)
        brow.addWidget(refresh_bk_btn)
        brow.addStretch()
        maint_card.body.addLayout(brow)
        lay.addWidget(maint_card)

        # بطاقة التوافق مع مدير المهام والنوافذ الإدارية (UI Access)
        uia_card = PanelCard("التوافق مع مدير المهام والنوافذ الإدارية (UI Access)", "security")
        self.uia_status_lbl = QLabel("")
        self.uia_status_lbl.setProperty("role", "hint")
        self.uia_status_lbl.setWordWrap(True)
        self.uia_status_lbl.setAlignment(ALIGN_RTL)
        uia_card.body.addWidget(self.uia_status_lbl)
        urow = QHBoxLayout()
        urow.setSpacing(10)
        self.uiaccess_btn = make_button(
            "تفعيل العمل داخل مدير المهام (UI Access)…",
            "security",
            tooltip="يُنشئ AutoHotkeyU64_UIA.exe الموقّع رسمياً ويحدّث مهمة الإقلاع للعمل داخل مدير المهام والنوافذ الإدارية بدون رفع صلاحيات تطبيقاتك",
        )
        self.uiaccess_btn.clicked.connect(self._enable_uiaccess)
        urow.addWidget(self.uiaccess_btn)
        urow.addStretch()
        uia_card.body.addLayout(urow)
        lay.addWidget(uia_card)
        lay.addStretch(1)

    def _export_pack(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "تصدير حزمة الاختصارات", "Flx_Hotkeys_Pack.ini", "INI (*.ini)"
        )
        if not path:
            return
        try:
            cfg = self.ctx.config()
            cfg.export_pack(path)
        except OSError as exc:
            QMessageBox.critical(self, "خطأ", f"فشل التصدير:\n{exc}")
            return
        self.ctx.show_status(f"تم تصدير الحزمة: {path}")

    def _import_pack(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "استيراد حزمة اختصارات", "", "INI (*.ini)"
        )
        if not path:
            return
        ans = QMessageBox.question(
            self,
            "استيراد حزمة",
            "ستُستبدل المفاتيح المتطابقة وتُضاف الباقية.\n"
            "تنبيه: قد تحتوي الحزمة على أوامر أو سكربتات تُنفَّذ تلقائيًا — "
            "استورد فقط من مصدر تثق به.\nمتابعة؟",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        try:
            cfg = self.ctx.config()
            count = cfg.import_pack(path)
        except (OSError, UnicodeError) as exc:
            QMessageBox.critical(self, "خطأ", f"فشل قراءة الحزمة:\n{exc}")
            return
        sent = post_reload()
        self.ctx.refresh_all()
        self.ctx.show_status(
            f"تم استيراد {count} اختصارًا" + ("" if sent else " (المحرك غير مشغّل)")
        )

    def _detect_basekey(self):
        name = KeyDetectDialog.detect(self, capture_chord=False, allow_mouse=False)
        if name:
            self.basekey_edit.setText(name)

    def _append_browse(self, field_key):
        edit, kind = self.folder_rows[field_key]
        if kind == "folder":
            path = QFileDialog.getExistingDirectory(self, "اختر مجلدًا")
        else:
            path, _ = QFileDialog.getOpenFileName(
                self, "اختر عملية", "", "Executable Files (*.exe)"
            )
            if path:
                path = os.path.basename(path)
        if not path:
            return
        current = edit.text().strip()
        edit.setText(f"{current},{path}" if current else path)

    def refresh(self):
        cfg = self.ctx.config()
        settings = cfg.get_settings()
        for field_key, (edit, _kind) in self.folder_rows.items():
            edit.setText(settings.get(field_key, ""))
        try:
            self.interval_spin.setValue(int(settings.get("CheckInterval", "1000")))
        except ValueError:
            self.interval_spin.setValue(1000)
        self.basekey_edit.setText(cfg.get_base_hotkey())
        self.chk_notify.setChecked(
            settings.get("ShowActivityNotifications", "0") in ("1", "true", "True")
        )
        self._refresh_backups()
        self._refresh_uia_status()

    def _refresh_uia_status(self):
        uia_exe = find_ahk_uia_exe()
        hwnd = find_flx_ahk_window()
        active_uia = is_hwnd_uiaccess(hwnd) if hwnd else False
        if active_uia:
            self.uia_status_lbl.setObjectName("StateOk")
            self.uia_status_lbl.setText(
                "مفعّل ويعمل الآن بصلاحية UI Access — تعمل الاختصارات وموسّع النصوص داخل مدير المهام والنوافذ الإدارية."
            )
            self.uiaccess_btn.setText("إعادة التحقق / إصلاح UI Access…")
        elif uia_exe:
            self.uia_status_lbl.setObjectName("StateOk")
            self.uia_status_lbl.setText(
                f"ملف UI Access جاهز ({os.path.basename(uia_exe)}) — أعد تشغيل المحرك لتفعيل العمل داخل مدير المهام."
            )
            self.uiaccess_btn.setText("تشغيل المحرك الآن بـ UI Access…")
        else:
            self.uia_status_lbl.setObjectName("StateBad")
            self.uia_status_lbl.setText(
                "غير مفعّل — يحظر ويندوز (UIPI) الاختصارات داخل مدير المهام والنوافذ الإدارية حتى إنشاء AutoHotkeyU64_UIA.exe (مرة واحدة فقط)."
            )
            self.uiaccess_btn.setText("تفعيل العمل داخل مدير المهام (UI Access)…")
        style = self.uia_status_lbl.style()
        style.unpolish(self.uia_status_lbl)
        style.polish(self.uia_status_lbl)

    def _enable_uiaccess(self):
        v2_exe = find_ahk_v2_exe()
        helper = os.path.join(SCRIPTS_DIR, "EnableFlxUIA.ahk")
        if not v2_exe:
            QMessageBox.warning(self, "تنبيه", "لم يُعثر على AutoHotkey v2 لتشغيل أداة EnableUIAccess الرسمية.")
            return
        if not os.path.isfile(helper):
            QMessageBox.warning(self, "تنبيه", f"ملف التهيئة غير موجود:\n{helper}")
            return
        rc = ctypes.windll.shell32.ShellExecuteW(
            None, "runas", v2_exe, f'"{helper}"', SCRIPTS_DIR, 1
        )
        if rc <= 32:
            QMessageBox.warning(self, "تنبيه", "أُلغيت العملية أو تعذّر طلب صلاحيات المسؤول (UAC).")
            return
        QTimer.singleShot(2500, self._refresh_uia_status)

    def _backups_dir(self):
        return os.path.join(BASE_DIR, "Backups")

    def _refresh_backups(self):
        self.backup_list.clear()
        d = self._backups_dir()
        if not os.path.isdir(d):
            return
        files = sorted(
            (
                f
                for f in os.listdir(d)
                if f.lower().startswith("flx_settings_") and f.lower().endswith(".ini")
            ),
            reverse=True,
        )
        for f in files[:20]:
            item = QListWidgetItem(svg_icon("save", "#8e96aa", 14), f)
            item.setTextAlignment(
                ALIGN_RTL
            )
            self.backup_list.addItem(item)

    def _restore_backup(self):
        item = self.backup_list.currentItem()
        if not item:
            QMessageBox.information(self, "تنبيه", "اختر نسخة احتياطية أولًا.")
            return
        name = item.text()
        src = os.path.join(self._backups_dir(), name)
        ans = QMessageBox.question(
            self,
            "تأكيد الاسترجاع",
            f"سيُستبدل ملف الإعدادات الحالي بالنسخة:\n{name}\n"
            "(تُحفظ نسخة أمان من الحالي أولًا) — متابعة؟",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        try:
            if os.path.exists(INI_PATH):
                backup_file(INI_PATH)
            shutil.copy2(src, INI_PATH)
        except OSError as exc:
            QMessageBox.critical(self, "خطأ", f"فشل الاسترجاع:\n{exc}")
            return
        post_reload()
        self.ctx.refresh_all()
        self.ctx.show_status(f"تم استرجاع النسخة: {name}")

    def _open_log(self):
        log = os.path.join(BASE_DIR, "FlxActivity.log")
        target = log if os.path.exists(log) else BASE_DIR
        args = (
            ["explorer.exe", "/select,", target]
            if os.path.exists(log)
            else ["explorer.exe", target]
        )
        subprocess.run(args, check=False)

    def _save(self):
        cfg = self.ctx.config()
        values = {}
        for field_key, (edit, _kind) in self.folder_rows.items():
            values[field_key] = edit.text().strip()
        values["CheckInterval"] = str(self.interval_spin.value())
        values["ShowActivityNotifications"] = "1" if self.chk_notify.isChecked() else "0"
        basekey = self.basekey_edit.text().strip()
        if not basekey:
            QMessageBox.warning(self, "خطأ", "لا يمكن ترك زر Flx فارغًا.")
            return
        try:
            cfg.update_settings(values)
            cfg.set_base_hotkey(basekey)
            cfg.save()
        except OSError as exc:
            QMessageBox.critical(self, "خطأ", f"فشل الحفظ:\n{exc}")
            return
        sent = post_reload()
        self.ctx.refresh_all()
        self.ctx.show_status(
            "تم حفظ الإعدادات"
            + (
                " وأُعيد تحميل المحرك"
                if sent
                else " (المحرك غير مشغّل — ستُطبَّق عند تشغيله)"
            )
        )


# ------------------------------------------------------------------ الصفحة 5: الأمان


class SecurityPage(QWidget):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.setObjectName("PageBody")
        save_btn = make_button(
            "حفظ قائمة العمليات", "save", "PrimaryButton", icon_color="#f0f4ff"
        )
        save_btn.clicked.connect(self._save_processes)
        lay = build_pinned_scroll_layout(self, [save_btn])

        lay.addWidget(
            build_page_header(
                "الأمان — وضع التسريع",
                "إغلاق تلقائي للعمليات والمجلدات المراقبة. التبديل اللحظي متاح عبر Flx + D",
                "security",
            )
        )

        # بطاقة الحالة الرئيسية
        hero = QFrame()
        hero.setObjectName("HeroCard")
        hl = QHBoxLayout(hero)
        hl.setContentsMargins(20, 18, 20, 18)
        hl.setSpacing(16)

        self.state_badge = QLabel()
        self.state_badge.setObjectName("SecurityBadgeOff")
        self.state_badge.setFixedSize(48, 48)
        self.state_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hl.addWidget(self.state_badge)

        scol = QVBoxLayout()
        scol.setSpacing(3)
        self.state_label = QLabel("--")
        self.state_label.setObjectName("GoldHeader")
        self.state_label.setAlignment(ALIGN_RTL)
        self.state_desc = QLabel(
            "يتابع المحرك العمليات والمجلدات المراقبة تلقائيًا أثناء التفعيل"
        )
        self.state_desc.setProperty("role", "hint")
        self.state_desc.setAlignment(ALIGN_RTL)
        scol.addWidget(self.state_label)
        scol.addWidget(self.state_desc)
        hl.addLayout(scol, 1)

        self.toggle_btn = make_button("", "security", "PrimaryButton", icon_color="#f0f4ff")
        self.toggle_btn.clicked.connect(self._toggle_mode)
        hl.addWidget(self.toggle_btn)
        lay.addWidget(hero)

        # بطاقة العمليات
        proc_card = PanelCard("العمليات التي تُغلق فورًا عند تفعيل الوضع", "terminal")
        self.proc_edit = QLineEdit()
        self.proc_edit.setPlaceholderText("telegram.exe,ui32.exe")
        proc_card.body.addWidget(self.proc_edit)
        prow = QHBoxLayout()
        add_proc = make_button("إضافة عملية…", "plus")
        add_proc.clicked.connect(self._add_process)
        prow.addWidget(add_proc)
        prow.addStretch()
        proc_card.body.addLayout(prow)
        lay.addWidget(proc_card)

        # بطاقة المجلدات المرتبطة
        folders_card = PanelCard("المجلدات المراقبة (تُدار تفصيليًا من صفحة الإعدادات)", "folder")
        self.folders_hint = QLabel("")
        self.folders_hint.setProperty("role", "hint")
        self.folders_hint.setAlignment(
            ALIGN_RTL
        )
        self.folders_hint.setWordWrap(True)
        folders_card.body.addWidget(self.folders_hint)
        frow = QHBoxLayout()
        go_settings = make_button("فتح صفحة الإعدادات", "settings")
        go_settings.clicked.connect(lambda: self.ctx.goto_page(4))
        frow.addWidget(go_settings)
        frow.addStretch()
        folders_card.body.addLayout(frow)
        lay.addWidget(folders_card)
        lay.addStretch(1)

    def refresh(self):
        cfg = self.ctx.config()
        settings = cfg.get_settings()
        active = settings.get("IsSecureMode", "0") in ("1", "true", "True")
        self.state_label.setObjectName("StateOk" if active else "StateBad")
        self.state_badge.setObjectName("SecurityBadgeOk" if active else "SecurityBadgeOff")
        for w in (self.state_label, self.state_badge):
            style = w.style()
            style.unpolish(w)
            style.polish(w)
        self.state_badge.setPixmap(
            svg_pixmap(
                "security" if active else "security_off",
                "#34d399" if active else "#f87171",
                22,
            )
        )
        self.state_label.setText("وضع التسريع مفعّل" if active else "وضع التسريع متوقف")
        self.toggle_btn.setText(
            " إيقاف الوضع الآن" if active else " تفعيل الوضع الآن"
        )
        self.proc_edit.setText(settings.get("ProcessNames", ""))
        folders = " / ".join(
            filter(
                None,
                [
                    settings.get("MonitoredFolders", ""),
                    settings.get("MonitoredFoldersWithSub", ""),
                ],
            )
        )
        excluded = settings.get("ExcludedFolders", "")
        self.folders_hint.setText(
            (f"مراقب: {folders}" if folders else "لا توجد مجلدات مراقبة")
            + (f"  —  مستثنى: {excluded}" if excluded else "")
        )

    def _toggle_mode(self):
        cfg = self.ctx.config()
        settings = cfg.get_settings()
        active = settings.get("IsSecureMode", "0") in ("1", "true", "True")

        if not active:
            procs = [
                p.strip() for p in settings.get("ProcessNames", "").split(",") if p.strip()
            ]
            lines = ["عند التفعيل سيعمل المحرك فورًا ودوريًا على إغلاق العمليات:"]
            lines += ["- " + p for p in (procs[:8] or ["—"])]
            if len(procs) > 8:
                lines.append(f"… و{len(procs) - 8} أخرى")
            watched = settings.get("MonitoredFoldersWithSub", "") or settings.get(
                "MonitoredFolders", ""
            )
            if watched:
                lines += ["", "وسيُغلق أي مجلد مستكشف داخل:", watched]
            ans = QMessageBox.question(
                self,
                "تفعيل وضع التسريع",
                "\n".join(lines),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return

        new_state = "1" if not active else "0"
        try:
            cfg.update_settings({"IsSecureMode": new_state})
            cfg.save()
        except OSError as exc:
            QMessageBox.critical(self, "خطأ", f"فشل الحفظ:\n{exc}")
            return
        sent = post_reload()
        self.ctx.refresh_all()
        msg = "تم تحديث وضع التسريع"
        if not sent:
            msg += " (المحرك غير مشغّل — ستُطبَّق الحالة عند تشغيله)"
        self.ctx.show_status(msg)

    def _add_process(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "اختر عملية", "", "Executable Files (*.exe)"
        )
        if not path:
            return
        name = os.path.basename(path)
        current = [p.strip() for p in self.proc_edit.text().split(",") if p.strip()]
        if name.lower() not in [p.lower() for p in current]:
            current.append(name)
            self.proc_edit.setText(",".join(current))

    def _save_processes(self):
        cfg = self.ctx.config()
        try:
            cfg.update_settings({"ProcessNames": self.proc_edit.text().strip()})
            cfg.save()
        except OSError as exc:
            QMessageBox.critical(self, "خطأ", f"فشل الحفظ:\n{exc}")
            return
        sent = post_reload()
        self.ctx.refresh_all()
        self.ctx.show_status(
            "تم حفظ قائمة العمليات" + ("" if sent else " (المحرك غير مشغّل)")
        )


# ------------------------------------------------------------------ الصفحة 6: توسيع النصوص


class TextExpanderDialog(QDialog):
    def __init__(self, parent, abbrev="", replacement=""):
        super().__init__(parent)
        self.setWindowTitle("اختصار توسيع نص")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 18, 18, 18)
        lay.setSpacing(10)

        lay.addWidget(make_field_label("الاختصار (حتى 40 حرفًا):"))
        self.abbrev = QLineEdit(abbrev)
        self.abbrev.setPlaceholderText("مثال: @@  أو  ;addr")
        lay.addWidget(self.abbrev)

        lay.addWidget(make_field_label("النص البديل:"))
        self.repl = QPlainTextEdit()
        self.repl.setPlainText(replacement)
        self.repl.setMinimumHeight(140)
        lay.addWidget(self.repl)

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch()
        ok = make_button("حفظ", "save", "PrimaryButton", icon_color="#f0f4ff")
        ok.setDefault(True)
        ok.clicked.connect(self._check)
        cancel = make_button("إلغاء", None, "GhostButton")
        cancel.clicked.connect(self.reject)
        row.addWidget(ok)
        row.addWidget(cancel)
        lay.addLayout(row)

    def _check(self):
        abbrev = self.abbrev.text().strip()
        if not abbrev:
            QMessageBox.warning(self, "خطأ", "يرجى إدخال الاختصار.")
            return
        if len(abbrev) > 40:
            QMessageBox.warning(self, "خطأ", "الاختصار يجب ألا يتجاوز 40 حرفًا.")
            return
        if any(ch in abbrev for ch in "\t\r\n"):
            QMessageBox.warning(
                self, "خطأ", "الاختصار لا يمكن أن يحتوي على تبويب أو سطر جديد."
            )
            return
        if not self.repl.toPlainText().strip():
            QMessageBox.warning(self, "خطأ", "يرجى إدخال النص البديل.")
            return
        self.accept()

    def values(self):
        return self.abbrev.text().strip(), self.repl.toPlainText()


class TextExpanderPage(QWidget):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.setObjectName("PageBody")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 22)
        lay.setSpacing(12)

        lay.addWidget(
            build_page_header(
                "توسيع النصوص",
                "اختصارات كتابة تتوسّع تلقائيًا أثناء الكتابة — مثل كتابة ;addr لتتحول فورًا لعنوانك الكامل بدون زر Flx",
                "expander",
            )
        )

        opts_card = PanelCard()
        opts = QHBoxLayout()
        opts.setSpacing(14)
        self.chk_enabled = QCheckBox("تفعيل توسيع النصوص")
        self.chk_enabled.setToolTip("إيقاف أو تشغيل استبدال كل الاختصارات مؤقتًا دون حذفها")
        self.chk_enabled.toggled.connect(self._save_options)
        self.chk_immediate = QCheckBox("توسيع فوري (بدون مسافة/إنتر)")
        self.chk_immediate.setToolTip(
            "عند التفعيل يتوسّع الاختصار فور كتابة آخر حرف منه دون انتظار مسافة أو إنتر"
        )
        self.chk_immediate.toggled.connect(self._save_options)
        self.te_status_lbl = QLabel("قيد الفحص")
        self.te_status_lbl.setObjectName("StateBad")
        self.start_btn = make_button(
            "تشغيل الموسّع",
            "play",
            tooltip="موسّع النصوص (TextExpander.ahk) يعمل تلقائيًا مع Flx.ahk — اضغط هنا لتشغيله أو إعادة تشغيله يدويًا",
        )
        self.start_btn.clicked.connect(self._start_daemon)
        opts.addWidget(self.chk_enabled)
        opts.addWidget(self.chk_immediate)
        opts.addStretch()
        opts.addWidget(self.te_status_lbl)
        opts.addWidget(self.start_btn)
        opts_card.body.addLayout(opts)
        lay.addWidget(opts_card)

        self.search = make_search_field()
        self.search.textChanged.connect(self._filter)
        lay.addWidget(self.search)

        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["الاختصار", "النص البديل"])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(38)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        header = self.table.horizontalHeader()
        header.setMinimumHeight(38)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.doubleClicked.connect(self._edit_selected)
        lay.addWidget(self.table, 1)

        btns = QHBoxLayout()
        btns.setSpacing(10)
        add_btn = make_button("إضافة", "plus", "PrimaryButton", icon_color="#f0f4ff")
        add_btn.clicked.connect(self._add)
        edit_btn = make_button("تعديل", "edit")
        edit_btn.clicked.connect(self._edit_selected)
        del_btn = make_button(
            "حذف المحدد", "trash", "DangerButton", icon_color="#fca5a5"
        )
        del_btn.clicked.connect(self._delete_selected)
        btns.addWidget(add_btn)
        btns.addWidget(edit_btn)
        btns.addWidget(del_btn)
        btns.addStretch()
        lay.addLayout(btns)

        note = QLabel(
            "كيف يعمل؟ اكتب الاختصار في أي برنامج ثم اضغط مسافة/إنتر (أو فورًا عند تفعيل «توسيع فوري»). "
            "يعمل تلقائيًا في الخلفية مع Flx.ahk، وتُطبَّق التعديلات خلال ثانية دون إعادة تشغيل."
        )
        note.setProperty("role", "hint")
        note.setWordWrap(True)
        lay.addWidget(note)

        self._empty = attach_empty_state(
            self.table, "لا اختصارات بعد — أضف أول واحد"
        )

    def _sync_daemon_state(self):
        running = find_text_expander_window() is not None
        self.te_status_lbl.setObjectName("StateOk" if running else "StateBad")
        style = self.te_status_lbl.style()
        style.unpolish(self.te_status_lbl)
        style.polish(self.te_status_lbl)
        self.te_status_lbl.setText("الموسّع نشط" if running else "الموسّع متوقف")
        self.start_btn.setText("إعادة تشغيل" if running else "تشغيل الآن")
        self.start_btn.setIcon(svg_icon("refresh" if running else "play", "#edf0f7", 15))

    def refresh(self):
        enabled, immediate = load_te_options()
        for chk, value in ((self.chk_enabled, enabled), (self.chk_immediate, immediate)):
            chk.blockSignals(True)
            chk.setChecked(value)
            chk.blockSignals(False)
        self._sync_daemon_state()
        self._fill()

    def _fill(self):
        entries = load_text_expander()
        self.table.setUpdatesEnabled(False)
        try:
            self.table.setRowCount(len(entries))
            for row, (abbrev, replacement) in enumerate(entries):
                item_key = QTableWidgetItem(abbrev)
                item_key.setFont(MONO_FONT)
                item_key.setData(Qt.ItemDataRole.UserRole, (abbrev, replacement))
                self.table.setItem(row, 0, item_key)
                preview = replacement.replace("\n", " [سطر جديد] ")
                item_value = QTableWidgetItem(preview)
                item_value.setToolTip(replacement)
                self.table.setItem(row, 1, item_value)
        finally:
            self.table.setUpdatesEnabled(True)
        self._filter(self.search.text())

    def _filter(self, term):
        term = term.strip().lower()
        for row in range(self.table.rowCount()):
            visible = not term
            if not visible:
                for col in range(2):
                    item = self.table.item(row, col)
                    if item and term in item.text().lower():
                        visible = True
                        break
            self.table.setRowHidden(row, not visible)
        self._empty()

    def _selected_rows(self):
        return sorted({index.row() for index in self.table.selectedIndexes()})

    def _save_entries(self, entries):
        try:
            save_text_expander(entries)
        except OSError as exc:
            QMessageBox.critical(self, "خطأ", f"فشل حفظ الملف:\n{exc}")
            return
        self._fill()
        self.ctx.show_status("حُفظ توسيع النصوص — يُطبَّق تلقائيًا خلال ثانية")

    def _add(self):
        dlg = TextExpanderDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        abbrev, replacement = dlg.values()
        entries = load_text_expander()
        if any(abbrev == old for old, _ in entries):
            ans = QMessageBox.question(
                self,
                "مستخدم بالفعل",
                f"الاختصار «{abbrev}» موجود. هل تريد استبدال نصه؟",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return
            entries = [
                (old, replacement if old == abbrev else text) for old, text in entries
            ]
        else:
            entries.append((abbrev, replacement))
        self._save_entries(entries)

    def _edit_selected(self, *_):
        rows = self._selected_rows()
        if len(rows) != 1:
            QMessageBox.information(self, "تعديل", "اختر اختصارًا واحدًا للتعديل.")
            return
        row = rows[0]
        item = self.table.item(row, 0)
        if not item:
            return
        old_abbrev, old_replacement = item.data(Qt.ItemDataRole.UserRole)
        dlg = TextExpanderDialog(self, old_abbrev, old_replacement)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        new_abbrev, new_replacement = dlg.values()
        entries = load_text_expander()
        if new_abbrev != old_abbrev and any(a == new_abbrev for a, _ in entries):
            QMessageBox.warning(self, "خطأ", "الاختصار الجديد مستخدم بالفعل.")
            return
        entries = [
            (new_abbrev, new_replacement) if a == old_abbrev else (a, r)
            for a, r in entries
        ]
        self._save_entries(entries)

    def _delete_selected(self):
        rows = self._selected_rows()
        if not rows:
            return
        targets = {
            self.table.item(row, 0).text() for row in rows if self.table.item(row, 0)
        }
        if not targets:
            return
        names = "\n".join(sorted(targets)[:8])
        ans = QMessageBox.question(
            self,
            "تأكيد الحذف",
            f"سيُحذف {len(targets)} اختصارًا:\n{names}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        entries = [(a, r) for a, r in load_text_expander() if a not in targets]
        self._save_entries(entries)

    def _save_options(self, *_):
        try:
            save_te_options(self.chk_enabled.isChecked(), self.chk_immediate.isChecked())
        except OSError as exc:
            QMessageBox.critical(self, "خطأ", f"فشل حفظ الخيارات:\n{exc}")
            return
        self.ctx.show_status("حُفظت خيارات توسيع النصوص")

    def _start_daemon(self):
        if not os.path.exists(TE_SCRIPT):
            QMessageBox.warning(self, "غير متاح", "ملف TextExpander.ahk غير موجود.")
            return
        ahk = find_ahk_interpreter()
        if not ahk:
            QMessageBox.warning(
                self, "غير متاح", "لم يُعثر على تثبيت AutoHotkey على هذا الجهاز."
            )
            return
        try:
            subprocess.Popen([ahk, TE_SCRIPT], cwd=SCRIPTS_DIR)
        except OSError as exc:
            QMessageBox.critical(self, "خطأ", f"فشل التشغيل:\n{exc}")
            return
        self.ctx.show_status("تم تشغيل موسّع النصوص")
        QTimer.singleShot(450, self._sync_daemon_state)


# ------------------------------------------------------------------ دليل التشغيل السريع


class QuickGuideDialog(QDialog):
    """نافذة دليل سريعة مصمّمة بهوية الواجهة وبدون إيموجي."""

    SHORTCUTS = [
        ("Flx + =", "فتح لوحة التحكم هذه (ضغطة ثانية للإخفاء)"),
        ("Flx + -", "عرض قائمة كل الاختصارات الجاهزة"),
        ("Flx + D", "تفعيل أو إيقاف وضع التركيز والتسريع"),
        ("Flx + Ctrl + T", "ترجمة النص المحدد أو التقاط الشاشة بنافذة منبثقة"),
        ("Flx + Numpad+", "تدوين ملاحظة سريعة بتاريخ ووقت دقيق"),
        ("Flx + Numpad(1/3/4/6)", "حفظ بالحافظة، ومع Shift للصق المباشر"),
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("دليل FlxAHK السريع")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 18)
        lay.setSpacing(14)

        lay.addWidget(
            build_page_header(
                "دليل FlxAHK السريع",
                "الزر الأساسي Flx هو المفتاح بين Shift الأيسر و Z (تشغيل عبر Flx.exe في الجوار)",
                "brand",
            )
        )

        sc_card = PanelCard("أهم الاختصارات الجاهزة", "hotkey")
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(1, 1)
        for i, (keys, desc) in enumerate(self.SHORTCUTS):
            pill = QLabel(keys)
            pill.setObjectName("HotkeyPreviewPill")
            pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl = QLabel(desc)
            lbl.setAlignment(ALIGN_RTL)
            lbl.setWordWrap(True)
            grid.addWidget(pill, i, 0)
            grid.addWidget(lbl, i, 1)
        sc_card.body.addLayout(grid)
        lay.addWidget(sc_card)

        tip_card = PanelCard("أول اختصار خلال 30 ثانية", "expander")
        step_lbl = QLabel(
            "1. افتح صفحة «اختصار جديد» (أو اضغط Ctrl+N).\n"
            "2. اكتب المفتاح أو اضغط «اكتشاف» ثم اضغط المفتاح فعليًا.\n"
            "3. اختر نوع الإجراء، عبّئ المسار أو الكود، ثم اضغط «إضافة الاختصار»."
        )
        step_lbl.setAlignment(ALIGN_RTL)
        step_lbl.setWordWrap(True)
        tip_card.body.addWidget(step_lbl)
        lay.addWidget(tip_card)

        btns = QHBoxLayout()
        btns.addStretch()
        ok = make_button("فهمت", "check", "PrimaryButton", icon_color="#f0f4ff")
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        btns.addWidget(ok)
        lay.addLayout(btns)


# ------------------------------------------------------------------ النافذة الرئيسية

PAGES = [
    ("home", "الرئيسية", "نظرة عامة على كل الاختصارات وحالة النظام"),
    ("hotkey", "اختصار جديد", "إضافة اختصار من أي نوع من نموذج واحد"),
    ("manage", "الإدارة", "تعديل وحذف الاختصارات وتنظيف السكربتات"),
    ("expander", "توسيع النصوص", "اختصارات كتابة تتوسّع تلقائيًا بدون Flx"),
    ("settings", "الإعدادات", "المجلدات المراقبة والعمليات وزر Flx الأساسي"),
    ("security", "الأمان", "التحكم بوضع التسريع وقائمة العمليات"),
]


class SidebarNavButton(QPushButton):
    """زر تنقل جانبي بأسلوب Cursor Studio بمحاذاة يمينية ثابتة وشريط تمييز عمودي متوهج."""

    def __init__(
        self,
        text: str,
        icon_name: str,
        object_name: str = "SidebarButton",
        normal_color: str = "#9ba6bc",
        hover_color: str = "#f1f5f9",
        active_color: str = "#58a6ff",
        icon_size: int = 18,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setObjectName(object_name)
        self._icon_name = icon_name
        self._icon_size = icon_size
        self._normal_color = normal_color
        self._hover_color = hover_color
        self._active_color = active_color
        self._hovered = False

        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 0, 14, 0)
        lay.setSpacing(11)

        self._icon_lbl = QLabel()
        self._icon_lbl.setFixedSize(icon_size, icon_size)
        self._icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._icon_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._icon_lbl.setStyleSheet("background: transparent; border: none;")

        self._text_lbl = QLabel(text)
        self._text_lbl.setObjectName("SidebarNavText")
        self._text_lbl.setAlignment(ALIGN_RTL)
        self._text_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        lay.addWidget(self._icon_lbl)
        lay.addWidget(self._text_lbl)
        lay.addStretch(1)

        self.toggled.connect(self._sync_icon)
        self._sync_icon()

    def text(self) -> str:
        return self._text_lbl.text()

    def setText(self, text: str) -> None:
        self._text_lbl.setText(text)

    def _sync_icon(self, _checked: bool = False) -> None:
        if self.isCheckable() and self.isChecked():
            color = self._active_color
        elif self._hovered:
            color = self._hover_color
        else:
            color = self._normal_color
        self._icon_lbl.setPixmap(svg_pixmap(self._icon_name, color=color, size=self._icon_size, scale=2))
        self.update()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self.isCheckable() and self.isChecked():
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(self._active_color))
            # شريط تمييز عمودي متوهج على الحافة اليمنى (مثل Cursor Studio)
            p.drawRoundedRect(QRect(self.width() - 5, 7, 3, max(10, self.height() - 14)), 1.5, 1.5)
            p.end()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self._sync_icon()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self._sync_icon()
        super().leaveEvent(event)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Flx Studio — لوحة تحكم FlxAHK")
        self.setWindowIcon(render_brand_icon())
        self.resize(1100, 745)
        self.setMinimumSize(940, 630)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self._cfg = FlxConfig(INI_PATH)
        self.settings_store = QSettings("FlxAHK", "GUI")
        self._page_sigs = {}
        self._dwm_applied = False

        central = QWidget()
        central.setObjectName("Central")
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # الشريط الجانبي (يمين لأن الاتجاه RTL — بنفس تسلسل Cursor Studio)
        sidebar = QWidget()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(222)
        side_lay = QVBoxLayout(sidebar)
        side_lay.setContentsMargins(12, 16, 12, 14)
        side_lay.setSpacing(6)

        brand = QFrame()
        brand.setObjectName("BrandCard")
        bl = QHBoxLayout(brand)
        bl.setContentsMargins(6, 2, 6, 4)
        bl.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(svg_pixmap("brand", size=36, scale=2))
        logo.setFixedSize(36, 36)
        bl.addWidget(logo)
        btext = QVBoxLayout()
        btext.setContentsMargins(0, 0, 0, 0)
        btext.setSpacing(0)
        app_title = QLabel("Flx Studio")
        app_title.setObjectName("AppTitle")
        app_title.setAlignment(ALIGN_RTL)
        app_sub = QLabel("Automation Engine v3")
        app_sub.setObjectName("AppSubTitle")
        app_sub.setAlignment(ALIGN_RTL)
        btext.addWidget(app_title)
        btext.addWidget(app_sub)
        bl.addLayout(btext, 1)
        side_lay.addWidget(brand)

        # شارة حالة المحرك مباشرة أسفل العنوان (مطابقة لـ Cursor Studio)
        self.engine_pill = QFrame()
        self.engine_pill.setObjectName("EnginePill")
        el = QHBoxLayout(self.engine_pill)
        el.setContentsMargins(12, 5, 12, 5)
        el.setSpacing(10)
        self.engine_dot = QLabel()
        self.engine_dot.setFixedSize(16, 16)
        self.engine_dot.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.engine_text = QLabel("المحرك قيد الفحص")
        self.engine_text.setObjectName("EnginePillText")
        self.engine_text.setAlignment(ALIGN_RTL)
        el.addWidget(self.engine_dot)
        el.addWidget(self.engine_text, 1)
        side_lay.addWidget(self.engine_pill)

        nav_lbl = QLabel("الأقسام")
        nav_lbl.setObjectName("NavSectionLabel")
        nav_lbl.setAlignment(ALIGN_RTL)
        side_lay.addWidget(nav_lbl)

        tab_accents = {
            3: ("emerald", "#22c55e"),
            5: ("amber", "#f59e0b"),
        }
        self.sidebar_group = QButtonGroup(self)
        self.sidebar_group.setExclusive(True)
        self.nav_buttons = []
        for i, (icon_name, label, tip) in enumerate(PAGES):
            acc_prop, acc_hex = tab_accents.get(i, ("cobalt", "#58a6ff"))
            btn = SidebarNavButton(label, icon_name, "SidebarButton", "#9ba6bc", "#f1f5f9", acc_hex, 18)
            btn.setProperty("accent", acc_prop)
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(f"{tip}  (Ctrl+{i + 1})")
            btn.clicked.connect(lambda _=False, idx=i: self.goto_page(idx))
            self.sidebar_group.addButton(btn)
            side_lay.addWidget(btn)
            self.nav_buttons.append(btn)
        self.nav_buttons[0].setChecked(True)
        side_lay.addStretch()

        # أزرار الإجراءات السريعة أسفل الشريط الجانبي (مثل Panic Swap / Cursors Folder في Cursor Studio)
        self.reload_side_btn = SidebarNavButton(
            "إعادة تحميل المحرك", "refresh", "SidebarActionBtn", "#7dd3fc", "#ffffff", "#38bdf8", 18
        )
        self.reload_side_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reload_side_btn.setToolTip("إرسال إعادة تحميل فورية لمحرك Flx.ahk")
        self.reload_side_btn.clicked.connect(self._reload_engine_action)
        side_lay.addWidget(self.reload_side_btn)

        self.scripts_dir_btn = SidebarNavButton(
            "مجلد السكربتات", "folder", "SidebarFooterBtn", "#9ba6bc", "#f8fafc", "#38bdf8", 18
        )
        self.scripts_dir_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.scripts_dir_btn.setToolTip("فتح مجلد Scripts في مستكشف ويندوز")
        self.scripts_dir_btn.clicked.connect(self._open_scripts_folder)
        side_lay.addWidget(self.scripts_dir_btn)

        self.help_btn = SidebarNavButton(
            "دليل سريع", "help", "SidebarFooterBtn", "#9ba6bc", "#f8fafc", "#38bdf8", 18
        )
        self.help_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.help_btn.setToolTip("أساسيات التشغيل خلال دقيقة")
        self.help_btn.clicked.connect(self.show_guide)
        side_lay.addWidget(self.help_btn)

        version = QLabel("Flx Studio v3 · PySide6")
        version.setObjectName("SidebarHint")
        version.setAlignment(Qt.AlignmentFlag.AlignCenter)
        version.setToolTip("تعمل هذه الواجهة مستقلة أيضًا:\npythonw Scripts\\FlxGUI.py")
        side_lay.addWidget(version)
        root.addWidget(sidebar)

        # المحتوى
        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)

        self.home_page = HomePage(self)
        self.add_page = AddPage(self)
        self.manage_page = ManagePage(self)
        self.te_page = TextExpanderPage(self)
        self.settings_page = SettingsPage(self)
        self.security_page = SecurityPage(self)

        self._page_widgets = [
            self.home_page,
            self.add_page,
            self.manage_page,
            self.te_page,
            self.settings_page,
            self.security_page,
        ]
        for page in self._page_widgets:
            self.stack.addWidget(page)

        # إشعار عائم بأسلوب Cursor Studio
        self._toast = QLabel("", central)
        self._toast.setObjectName("StudioToast")
        self._toast.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._toast.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._toast.hide()
        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(self._toast.hide)

        self.status_hint = QLabel("F5 تحديث  |  Ctrl+F بحث  |  Ctrl+N اختصار جديد")
        self.status_hint.setObjectName("StatusHintPill")
        self.statusBar().addPermanentWidget(self.status_hint)
        self.statusBar().showMessage("جاهز")

        self._bind_shortcuts()
        self.refresh_all(eager=True)

        geometry = self.settings_store.value("geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)

        if self.settings_store.value("onboarded") is None:
            self.settings_store.setValue("onboarded", 1)
            QTimer.singleShot(400, self.show_guide)

        self._live_timer = QTimer(self)
        self._live_timer.setInterval(3000)
        self._live_timer.timeout.connect(self._poll_live_indicators)
        self._live_timer.start()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._dwm_applied:
            self._dwm_applied = True
            apply_dark_titlebar(self)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "_toast") and self._toast.isVisible():
            self._reposition_toast()

    def _reposition_toast(self) -> None:
        cw = self.centralWidget()
        if cw is None:
            return
        self._toast.adjustSize()
        tw = min(cw.width() - 40, max(160, self._toast.width() + 8))
        th = self._toast.height()
        self._toast.setGeometry((cw.width() - tw) // 2, cw.height() - th - 16, tw, th)
        self._toast.raise_()

    def _reload_engine_action(self):
        if post_reload():
            self.show_status("تم إرسال أمر إعادة تحميل محرك Flx بنجاح")
            QTimer.singleShot(700, self._update_engine_indicator)
        else:
            self.show_status("محرك Flx غير مشغّل حاليًا")

    def _open_scripts_folder(self):
        try:
            os.startfile(SCRIPTS_DIR)
        except OSError:
            pass

    def _poll_live_indicators(self):
        if not self.isVisible():
            return
        self._update_engine_indicator()
        cur = self.stack.currentWidget()
        if cur is self.te_page:
            self.te_page._sync_daemon_state()
        elif cur is self.settings_page:
            self.settings_page._refresh_uia_status()

    def _bind_shortcuts(self):
        QShortcut(QKeySequence("F5"), self).activated.connect(self._shortcut_refresh)
        QShortcut(QKeySequence("Ctrl+F"), self).activated.connect(self._focus_search)
        QShortcut(QKeySequence("Ctrl+N"), self).activated.connect(self._shortcut_new)
        for i in range(len(PAGES)):
            QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self).activated.connect(
                lambda idx=i: self.goto_page(idx)
            )

    def _shortcut_refresh(self):
        self.refresh_all()
        self.show_status("تم تحديث البيانات من القرص")

    def _shortcut_new(self):
        self.goto_page(1)
        self.add_page.key_edit.setFocus()

    def _update_engine_indicator(self):
        hwnd = find_flx_ahk_window()
        running = hwnd is not None
        uia_on = is_hwnd_uiaccess(hwnd) if running else False
        self.engine_pill.setProperty("running", running)
        style = self.engine_pill.style()
        style.unpolish(self.engine_pill)
        style.polish(self.engine_pill)
        self.engine_dot.setPixmap(
            svg_pixmap("dot", "#22c55e" if running else "#f59e0b", 10)
        )
        if running:
            self.engine_text.setText("محرك Flx نشط (UIA)" if uia_on else "محرك Flx نشط")
            self.engine_pill.setToolTip(
                "يعمل بصلاحية UI Access (متوافق مع مدير المهام والنوافذ الإدارية)"
                if uia_on
                else "يعمل بدون UI Access — فعّله من صفحة الإعدادات للعمل داخل مدير المهام"
            )
        else:
            self.engine_text.setText("المحرك متوقف")
            self.engine_pill.setToolTip("محرك Flx غير نشط حالياً")

    def show_guide(self):
        QuickGuideDialog(self).exec()

    # ---------- API للصفحات ----------

    def config(self):
        self._cfg = FlxConfig(INI_PATH)
        return self._cfg

    def show_status(self, message):
        self.statusBar().showMessage(message, 5000)
        if message and hasattr(self, "_toast") and self.isVisible():
            self._toast.setText(message)
            self._toast.show()
            self._reposition_toast()
            self._toast_timer.start(2600)

    def _disk_signature(self):
        sigs = []
        for path in (INI_PATH, TE_TSV, TE_INI, SCRIPTS_DIR):
            try:
                st = os.stat(path)
                sigs.append((st.st_mtime_ns, st.st_size))
            except OSError:
                sigs.append(None)
        return tuple(sigs)

    def goto_page(self, index):
        if not (0 <= index < len(self._page_widgets)):
            return
        self.nav_buttons[index].setChecked(True)
        if self.stack.currentIndex() != index:
            self.stack.setCurrentIndex(index)
        sig = self._disk_signature()
        if self._page_sigs.get(index) != sig:
            self.refresh_page(index, sig=sig)
        self._update_engine_indicator()
        if index == 3:
            self.te_page._sync_daemon_state()

    def refresh_page(self, index, sig=None):
        if 0 <= index < len(self._page_widgets):
            page = self._page_widgets[index]
            refresh = getattr(page, "refresh", None)
            if callable(refresh):
                refresh()
            self._page_sigs[index] = sig if sig is not None else self._disk_signature()

    def refresh_all(self, eager=False):
        sig = self._disk_signature()
        self._page_sigs.clear()
        if eager:
            for i in range(len(self._page_widgets)):
                self.refresh_page(i, sig=sig)
        else:
            self.refresh_page(self.stack.currentIndex(), sig=sig)
        self._update_engine_indicator()

    def open_edit_dialog(self, entry):
        cfg = FlxConfig(INI_PATH)
        dlg = HotkeyEditDialog(self, cfg, entry, on_saved=self.refresh_all)
        dlg.exec()

    def _focus_search(self):
        idx = self.stack.currentIndex()
        page = self._page_widgets[idx] if 0 <= idx < len(self._page_widgets) else None
        search = getattr(page, "search", None)
        if search is None:
            self.goto_page(0)
            search = self.home_page.search
        search.setFocus()
        search.selectAll()

    def closeEvent(self, event):
        event.ignore()
        self.hide_to_tray()

    # ---------- الإقامة في جوار النظام ----------

    def show_window(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def hide_to_tray(self):
        self.settings_store.setValue("geometry", self.saveGeometry())
        self.hide()
        with contextlib.suppress(OSError):
            ctypes.windll.kernel32.SetProcessEmptyWorkingSet(-1)
        self._tray_hint()

    def _create_tray(self):
        self.tray = QSystemTrayIcon(render_brand_icon(), self)
        self.tray.setToolTip("FlxAHK — لوحة التحكم\nنقرة مزدوجة: إظهار")
        menu = QMenu()
        act_show = menu.addAction("إظهار")
        act_hide = menu.addAction("إخفاء")
        menu.addSeparator()
        act_quit = menu.addAction("خروج")
        act_show.triggered.connect(self.show_window)
        act_hide.triggered.connect(self.hide_to_tray)
        act_quit.triggered.connect(self._quit_from_tray)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._tray_activated)
        self.tray.show()

    def _tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            if self.isVisible():
                self.hide_to_tray()
            else:
                self.show_window()

    def _tray_hint(self):
        if getattr(self, "_hint_shown", False) or not hasattr(self, "tray"):
            return
        self._hint_shown = True
        self.tray.showMessage(
            "FlxAHK",
            "لا تزال الواجهة تعمل بالخلفية — أيقونتها في جوار النظام،\n"
            "والخروج الكامل من قائمتها (زر أيمن -> خروج).",
            QSystemTrayIcon.MessageIcon.Information,
            5000,
        )

    def _quit_from_tray(self):
        self.settings_store.setValue("geometry", self.saveGeometry())
        if getattr(self, "tray", None):
            self.tray.hide()
        QApplication.quit()


# ------------------------------------------------------------------ نسخة واحدة فقط

SINGLE_INSTANCE_KEY = "FlxAHK_GUI"


class SingleInstance:
    """قفل نسخة واحدة عبر named pipe + بروتوكول أوامر نصية: show / hide / toggle / quit."""

    def __init__(self, on_command):
        self.server = None
        self.on_command = on_command

    def try_lock(self):
        socket = QLocalSocket()
        socket.connectToServer(SINGLE_INSTANCE_KEY)
        if socket.waitForConnected(300):
            socket.write(b"show\n")
            socket.flush()
            socket.waitForBytesWritten(300)
            socket.disconnectFromServer()
            return False
        QLocalServer.removeServer(SINGLE_INSTANCE_KEY)
        self.server = QLocalServer()
        self.server.newConnection.connect(self._on_connection)
        self.server.listen(SINGLE_INSTANCE_KEY)
        return True

    def _on_connection(self):
        if self.server is None:
            return
        socket = self.server.nextPendingConnection()
        if not socket:
            return

        buffer = bytearray()

        def _handle_ready_read():
            while socket.bytesAvailable():
                buffer.extend(socket.read(64).data())
            while b"\n" in buffer:
                line, _, _rest = buffer.partition(b"\n")
                del buffer[: len(line) + 1]
                cmd = line.decode("utf-8", errors="replace").strip()
                if cmd:
                    self.on_command(cmd)

        socket.readyRead.connect(_handle_ready_read)


# ------------------------------------------------------------------ التشغيل


def apply_app_font(app):
    """ضبط خط عربي/لاتيني متوازن وإزالة مستطيلات التركيز المنقطة في ويندوز."""
    clean_style = getattr(app, "_flx_clean_style", None)
    if clean_style is None and not isinstance(app.style(), FlxCleanStyle):
        # عند تفعيل ورقة الأنماط يستبدل Qt المظهر الظاهر بـ QStyleSheetStyle فوق المظهر الأساسي
        base = None if app.styleSheet() else app.style()
        clean_style = FlxCleanStyle(base) if base is not None else FlxCleanStyle()
        app._flx_clean_style = clean_style
        app.setStyle(clean_style)
    elif isinstance(app.style(), FlxCleanStyle):
        app._flx_clean_style = app.style()
    font = QFont()
    font.setFamilies(["IBM Plex Sans Arabic", "Cairo", "Tahoma", "Segoe UI"])
    font.setPointSize(10)
    app.setFont(font)


class _DarkTitlebarFilter(QObject):
    """يطبق شريط العنوان الداكن #0F1219 تلقائيًا على كل نافذة وحوار ورسالة."""

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Show and isinstance(obj, QWidget) and obj.isWindow():
            apply_dark_titlebar(obj)
        return False


def main():
    app = QApplication(sys.argv)
    app.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
    app.setQuitOnLastWindowClosed(False)
    apply_app_font(app)
    load_stylesheet(app)
    dwm_filter = _DarkTitlebarFilter(app)
    app.installEventFilter(dwm_filter)

    def handle_command(cmd):
        win = window_holder.get("win")
        if not win:
            return
        if cmd == "show":
            win.show_window()
        elif cmd == "hide":
            win.hide_to_tray()
        elif cmd == "toggle":
            win.show_window() if not win.isVisible() else win.hide_to_tray()
        elif cmd == "quit":
            win._quit_from_tray()

    window_holder = {}
    guard = SingleInstance(handle_command)
    if not guard.try_lock():
        sys.exit(0)

    window = MainWindow()
    window_holder["win"] = window
    window._create_tray()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
