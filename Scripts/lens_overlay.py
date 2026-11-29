"""
lens_overlay.py — عارض الترجمة الفورية فوق الصورة بأسلوب Google Lens / Circle to Search لـ FlxAHK.

المزايا:
- نافذة PySide6 أصلية بدقة 1:1 حقيقية متوافقة مع الشاشات المتعددة ومعاملات التحجيم (HiDPI).
- شريط تحميل عائم فوري أثناء المعالجة مع إمكانية الإلغاء بـ Esc في أي لحظة.
- تكبير وتصغير فائق النقاء (Viewport Lanczos + UnsharpMask) بعجلة الماوس أو Ctrl+A أو +/-، وسحب للتنقل.
- شريط أدوات زجاجي عائم: تبديل/عكس اللغات، معاينة الأصل لحظياً (زر الأصل أو Space)، نسخ النص (Ctrl+C)، وتثبيت النتيجة كقصاصة عائمة عبر pin_to_screen.py.
"""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
from dataclasses import dataclass, field
import os
import subprocess
import sys
import tempfile
from typing import Any

from PIL import Image, ImageFilter
from PySide6.QtCore import QPoint, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPixmap,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from flx_icons import svg_icon  # noqa: E402
from lens_engine import (  # noqa: E402
    LANGUAGES,
    SOURCE_LANGUAGE_CODES,
    TARGET_LANGUAGE_CODES,
    TEMP_WORK_DIR,
    TranslatorService,
    cleanup_stale_temp_files,
    load_lens_settings,
    save_lens_settings,
)

PID_LOCK_FILE = os.path.join(tempfile.gettempdir(), "flx_lens_overlay.pid")

ONLINE_ACCENT = "#60A5FA"
ERROR_ACCENT = "#FF5252"

MIN_ZOOM = 1.0
MAX_ZOOM = 4.0


@dataclass
class OverlaySessionData:
    """حزمة بيانات جلسة العرض فوق الشاشة لتقليل عدد المعاملات الممرّرة."""

    service: TranslatorService
    full_img: Image.Image
    crop_img: Image.Image
    crop_box: tuple[int, int, int, int] | None
    mon_rect: tuple[int, int, int, int]
    initial_result: dict[str, Any]
    source_lang: str
    target_lang: str
    auto_copy: bool
    temp_files: list[str] = field(default_factory=list)


@dataclass
class TranslationJob:
    """طلب ترجمة واحد يُمرَّر لخيط العمل الخلفي."""

    service: TranslatorService
    crop_img: Image.Image
    full_img: Image.Image
    crop_box: tuple[int, int, int, int] | None
    target_lang: str
    source_lang: str


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


def get_physical_monitor_scale(px: int, py: int) -> float:
    """يرجع معامل DPI الحقيقي للشاشة عند الإحداثيات الفيزيائية المعطاة."""
    try:
        user32 = ctypes.windll.user32
        shcore = ctypes.windll.shcore
        pt = _POINT(int(px), int(py))
        hmon = user32.MonitorFromPoint(pt, 2)  # MONITOR_DEFAULTTONEAREST
        if hmon:
            dpi_x = wintypes.UINT(96)
            dpi_y = wintypes.UINT(96)
            res = shcore.GetDpiForMonitor(
                wintypes.HMONITOR(hmon), 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y)
            )
            if res == 0 and dpi_x.value >= 96:
                return float(dpi_x.value) / 96.0
    except (OSError, AttributeError):
        pass
    return 1.0


def set_window_rect_physical(hwnd: int, x: int, y: int, w: int, h: int, activate: bool = True) -> None:
    """يضبط موضع وحجم النافذة بالإحداثيات الفيزيائية الدقيقة 1:1."""
    try:
        flags = 0x0040  # SWP_SHOWWINDOW
        if not activate:
            flags |= 0x0010  # SWP_NOACTIVATE
        ctypes.windll.user32.SetWindowPos(
            wintypes.HWND(hwnd),
            wintypes.HWND(-1),  # HWND_TOPMOST
            int(x),
            int(y),
            int(w),
            int(h),
            flags,
        )
    except (OSError, AttributeError):
        pass


def pil_to_qpixmap(img: Image.Image, dpr: float = 1.0) -> QPixmap:
    """يحول PIL Image إلى QPixmap بسرعة عالية ودقة HiDPI."""
    rgba = img if img.mode == "RGBA" else img.convert("RGBA")
    data = rgba.tobytes("raw", "RGBA")
    qimg = QImage(data, rgba.width, rgba.height, rgba.width * 4, QImage.Format.Format_RGBA8888)
    pm = QPixmap.fromImage(qimg.copy())
    pm.setDevicePixelRatio(dpr)
    return pm


def write_pid_lock() -> None:
    try:
        with open(PID_LOCK_FILE, "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
    except OSError:
        pass


def clear_pid_lock() -> None:
    try:
        if os.path.exists(PID_LOCK_FILE):
            with open(PID_LOCK_FILE, "r", encoding="utf-8") as f:
                if f.read().strip() == str(os.getpid()):
                    os.remove(PID_LOCK_FILE)
    except OSError:
        pass


def _find_pythonw() -> str:
    exe_dir = os.path.dirname(sys.executable)
    pyw = os.path.join(exe_dir, "pythonw.exe")
    if os.path.isfile(pyw):
        return pyw
    return sys.executable


class TranslateWorker(QThread):
    """خيط ترجمة خلفي غير حاجب للواجهة."""

    finished_result = Signal(dict)

    def __init__(self, job: TranslationJob, parent=None):
        super().__init__(parent)
        self._job = job

    def run(self):
        try:
            result = self._job.service.translate_image(
                image=self._job.crop_img,
                full_image=self._job.full_img,
                crop_box=self._job.crop_box,
                target_lang=self._job.target_lang,
                source_lang=self._job.source_lang,
            )
        except Exception as exc:
            result = {
                "success": False,
                "error": f"خطأ غير متوقع أثناء الترجمة: {exc}",
            }
        self.finished_result.emit(result)


class FloatingStatusDialog(QWidget):
    """كبسولة تحميل / خطأ عائمة أنيقة بنفس هوية FlxAHK في أعلى منتصف الشاشة."""

    cancel_requested = Signal()

    def __init__(self, mon_rect: tuple[int, int, int, int], parent=None):
        super().__init__(parent)
        self._mon_x, self._mon_y, self._mon_w, self._mon_h = mon_rect
        self._scale = get_physical_monitor_scale(
            self._mon_x + self._mon_w // 2, self._mon_y + self._mon_h // 2
        )

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)

        self._card = QFrame(self)
        self._card.setObjectName("statusCard")
        card_layout = QVBoxLayout(self._card)
        card_layout.setContentsMargins(16, 12, 16, 12)
        card_layout.setSpacing(10)

        top_row = QHBoxLayout()
        top_row.setSpacing(10)

        self._badge = QLabel(self._card)
        self._badge.setObjectName("badge")

        self._msg = QLabel(self._card)
        self._msg.setObjectName("msg")
        self._msg.setWordWrap(True)

        self._close_btn = QPushButton("×", self._card)
        self._close_btn.setObjectName("closeBtn")
        self._close_btn.setFixedSize(26, 26)
        self._close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._close_btn.clicked.connect(self.cancel_requested.emit)

        top_row.addWidget(self._badge)
        top_row.addWidget(self._msg, 1)
        top_row.addWidget(self._close_btn)
        card_layout.addLayout(top_row)

        root_layout.addWidget(self._card)

        self._dots = 0
        self._base_loading_msg = ""
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(360)
        self._anim_timer.timeout.connect(self._tick_loading)

        self.set_loading()

    def _apply_style(self, accent: str) -> None:
        self.setStyleSheet(
            f"""
            QFrame#statusCard {{
                background-color: rgba(18, 21, 29, 242);
                border: 1.5px solid {accent};
                border-radius: 14px;
            }}
            QLabel#badge {{
                color: {accent};
                font-family: "Segoe UI";
                font-size: 13px;
                font-weight: 700;
                padding: 2px 6px;
                background-color: rgba(255, 255, 255, 12);
                border-radius: 8px;
            }}
            QLabel#msg {{
                color: #E8EBF2;
                font-family: "Segoe UI";
                font-size: 13px;
                font-weight: 500;
            }}
            QPushButton#closeBtn {{
                background-color: rgba(255, 82, 82, 32);
                color: #FF6B6B;
                border: 1px solid rgba(255, 82, 82, 90);
                border-radius: 8px;
                font-weight: 700;
                font-size: 12px;
            }}
            QPushButton#closeBtn:hover {{
                background-color: #FF5252;
                color: #FFFFFF;
            }}
            QPushButton#primaryBtn {{
                background-color: rgba(0, 230, 118, 38);
                color: #00E676;
                border: 1px solid #00E676;
                border-radius: 9px;
                padding: 6px 14px;
                font-family: "Segoe UI";
                font-size: 12px;
                font-weight: 700;
            }}
            QPushButton#primaryBtn:hover {{
                background-color: #00E676;
                color: #0E1117;
            }}
            QPushButton#secondaryBtn {{
                background-color: rgba(96, 165, 250, 32);
                color: #93C5FD;
                border: 1px solid rgba(96, 165, 250, 120);
                border-radius: 9px;
                padding: 6px 14px;
                font-family: "Segoe UI";
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton#secondaryBtn:hover {{
                background-color: #60A5FA;
                color: #0E1117;
            }}
            """
        )

    def _reposition_top_center(self) -> None:
        self.adjustSize()
        log_w = max(400, self.sizeHint().width())
        log_h = self.sizeHint().height()
        self.resize(log_w, log_h)
        phys_w = int(round(log_w * self._scale))
        phys_h = int(round(log_h * self._scale))
        px = self._mon_x + (self._mon_w - phys_w) // 2
        py = self._mon_y + int(round(24 * self._scale))
        set_window_rect_physical(int(self.winId()), px, py, phys_w, phys_h, activate=False)

    def _tick_loading(self) -> None:
        self._dots = (self._dots + 1) % 4
        self._msg.setText(self._base_loading_msg + ("." * self._dots))

    def set_loading(self, custom_msg: str | None = None) -> None:
        self._apply_style(ONLINE_ACCENT)
        self._badge.setText("عدسة Google")
        self._base_loading_msg = custom_msg or "جارٍ الترجمة فوق الصورة"
        self._dots = 0
        self._msg.setText(self._base_loading_msg + "...")
        self._anim_timer.start()
        self.show()
        self._reposition_top_center()

    def set_error(self, message: str) -> None:
        self._anim_timer.stop()
        self._apply_style(ERROR_ACCENT)
        self._badge.setText("تعذرت الترجمة")
        self._msg.setText(message)
        self.show()
        self._reposition_top_center()
        self.activateWindow()
        self.setFocus()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Escape, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.cancel_requested.emit()
            return
        super().keyPressEvent(event)


class LensOverlayWindow(QWidget):
    """نافذة عرض الصورة المترجمة بملء الشاشة 1:1 مع شريط عائم وتكبير فائق النقاء."""

    def __init__(self, session: OverlaySessionData, parent=None):
        super().__init__(parent)
        self._service = session.service
        self._full_img = session.full_img.convert("RGBA")
        self._crop_img = session.crop_img.convert("RGBA")
        self._crop_box = session.crop_box
        self._mon_x, self._mon_y, self._mon_w, self._mon_h = session.mon_rect
        self._scale = get_physical_monitor_scale(
            self._mon_x + self._mon_w // 2, self._mon_y + self._mon_h // 2
        )
        self._temp_files = session.temp_files
        self._auto_copy = session.auto_copy

        self._source_lang = session.source_lang or "auto"
        self._target_lang = session.target_lang or "ar"
        self._detected_lang = session.initial_result.get("detected_language") or "en"
        self._translated_text = session.initial_result.get("translated_text", "")
        self._elapsed_ms = int(session.initial_result.get("elapsed_ms", 0))
        self._region_overlay_path = session.initial_result.get("region_overlay_path")
        self._overlay_path = session.initial_result.get("overlay_path")

        self._master_translated = self._load_master_image(self._overlay_path) or self._full_img
        self._show_original = False
        self._toolbar_hidden = False

        self._zoom = 1.0
        self._pan_x = 0.0
        self._pan_y = 0.0
        self._dragging = False
        self._drag_last_pos = QPoint()
        self._wheel_accum = 0
        self._display_pixmap: QPixmap | None = None

        self._worker: TranslateWorker | None = None
        self._updating_combos = False

        self._toolbar_dragging = False
        self._toolbar_drag_offset = QPoint()
        self._toolbar_custom_pos = False

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Window
        )
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)

        self._build_toolbar()
        self._refresh_toolbar_state()
        self._rebuild_display_pixmap()

        if self._auto_copy and self._translated_text:
            QApplication.clipboard().setText(self._translated_text)

    def _load_master_image(self, path: str | None) -> Image.Image | None:
        if not path or not os.path.exists(path):
            return None
        try:
            with Image.open(path) as im:
                rgba = im.convert("RGBA")
                if rgba.size != (self._mon_w, self._mon_h):
                    rgba = rgba.resize((self._mon_w, self._mon_h), Image.Resampling.LANCZOS)
                return rgba
        except (OSError, ValueError):
            return None

    def show_on_target_monitor(self) -> None:
        log_w = max(1, int(round(self._mon_w / self._scale)))
        log_h = max(1, int(round(self._mon_h / self._scale)))
        self.resize(log_w, log_h)
        self.show()
        set_window_rect_physical(
            int(self.winId()), self._mon_x, self._mon_y, self._mon_w, self._mon_h, activate=True
        )
        self._position_toolbar_default()
        self.raise_()
        self.activateWindow()
        self.setFocus()

    # ---------------- Floating Glass Capsule Toolbar ----------------
    def _build_toolbar(self) -> None:
        self._toolbar = QFrame(self)
        self._toolbar.setObjectName("lensToolbar")
        self._toolbar.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        layout = QHBoxLayout(self._toolbar)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(6)

        # 1. Google Lens Status Badge
        self._mode_btn = QLabel(self._toolbar)
        self._mode_btn.setObjectName("modeBadge")
        layout.addWidget(self._mode_btn)

        layout.addWidget(self._make_divider())

        # 2. Source Language Combo
        self._src_combo = QComboBox(self._toolbar)
        self._src_combo.setObjectName("langCombo")
        self._src_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        self._src_combo.setMinimumWidth(132)
        for code in SOURCE_LANGUAGE_CODES:
            self._src_combo.addItem(LANGUAGES[code], code)
        self._src_combo.currentIndexChanged.connect(self._on_source_changed)
        layout.addWidget(self._src_combo)

        # 3. Swap Button
        self._swap_btn = QPushButton("⇄", self._toolbar)
        self._swap_btn.setObjectName("iconBtn")
        self._swap_btn.setFixedSize(32, 30)
        self._swap_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._swap_btn.setToolTip("عكس لغتي المصدر والهدف")
        self._swap_btn.clicked.connect(self._swap_languages)
        layout.addWidget(self._swap_btn)

        # 4. Target Language Combo
        self._tgt_combo = QComboBox(self._toolbar)
        self._tgt_combo.setObjectName("langCombo")
        self._tgt_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        self._tgt_combo.setMinimumWidth(104)
        for code in TARGET_LANGUAGE_CODES:
            self._tgt_combo.addItem(LANGUAGES[code], code)
        self._tgt_combo.currentIndexChanged.connect(self._on_target_changed)
        layout.addWidget(self._tgt_combo)

        layout.addWidget(self._make_divider())

        # 5. Peek Original Button (Press & Hold or Spacebar)
        self._peek_btn = QPushButton("الأصل", self._toolbar)
        self._peek_btn.setObjectName("toolBtn")
        self._peek_btn.setIcon(svg_icon("search", "#9BA6BC", 14))
        self._peek_btn.setIconSize(QSize(14, 14))
        self._peek_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._peek_btn.setToolTip("اضغط مع الاستمرار (أو مفتاح المسافة Space) لمعاينة الصورة الأصلية")
        self._peek_btn.pressed.connect(lambda: self._set_peek_original(True))
        self._peek_btn.released.connect(lambda: self._set_peek_original(False))
        layout.addWidget(self._peek_btn)

        # 6. Copy Translated Text Button
        self._copy_btn = QPushButton("نسخ", self._toolbar)
        self._copy_btn.setObjectName("toolBtn")
        self._copy_btn.setIcon(svg_icon("copy", "#D6DCE8", 14))
        self._copy_btn.setIconSize(QSize(14, 14))
        self._copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._copy_btn.setToolTip("نسخ النص المترجم للحافظة (Ctrl+C)")
        self._copy_btn.clicked.connect(self._copy_translated_text)
        layout.addWidget(self._copy_btn)

        # 7. Pin to Screen Button (Handoff to FlxAHK's pin_to_screen.py)
        self._pin_btn = QPushButton("تثبيت", self._toolbar)
        self._pin_btn.setObjectName("toolBtn")
        self._pin_btn.setIcon(svg_icon("pin", "#38BDF8", 14))
        self._pin_btn.setIconSize(QSize(14, 14))
        self._pin_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._pin_btn.setToolTip("تثبيت الصورة المترجمة كقصاصة عائمة فوق النوافذ (P)")
        self._pin_btn.clicked.connect(self._pin_translated_image)
        layout.addWidget(self._pin_btn)

        # 8. Zoom Readout Chip (clickable to reset zoom)
        self._zoom_btn = QPushButton("100%", self._toolbar)
        self._zoom_btn.setObjectName("zoomBtn")
        self._zoom_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._zoom_btn.setToolTip("انقر لإعادة التكبير إلى 100% (Ctrl+0)")
        self._zoom_btn.clicked.connect(self.reset_zoom)
        self._zoom_btn.hide()
        layout.addWidget(self._zoom_btn)

        layout.addWidget(self._make_divider())

        # 9. Close Button
        self._close_btn = QPushButton(self._toolbar)
        self._close_btn.setObjectName("closeBtn")
        self._close_btn.setIcon(svg_icon("close", "#FF6B6B", 14))
        self._close_btn.setIconSize(QSize(14, 14))
        self._close_btn.setFixedSize(30, 30)
        self._close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._close_btn.setToolTip("إغلاق العارض (Esc أو Enter)")
        self._close_btn.clicked.connect(self.close)
        layout.addWidget(self._close_btn)

        # Transient toast chip below toolbar for quick feedback
        self._toast_lbl = QLabel(self)
        self._toast_lbl.setObjectName("toastChip")
        self._toast_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._toast_lbl.hide()
        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(self._toast_lbl.hide)

        # Make toolbar draggable on its background
        self._toolbar.installEventFilter(self)

    def _make_divider(self) -> QFrame:
        line = QFrame(self._toolbar)
        line.setFrameShape(QFrame.Shape.VLine)
        line.setFixedSize(1, 20)
        line.setStyleSheet("background-color: rgba(255, 255, 255, 28); border: none;")
        return line

    def _apply_toolbar_style(self, accent: str) -> None:
        self._toolbar.setStyleSheet(
            f"""
            QFrame#lensToolbar {{
                background-color: rgba(16, 19, 28, 236);
                border: 1.5px solid {accent};
                border-radius: 15px;
            }}
            QLabel#modeBadge {{
                background-color: rgba(255, 255, 255, 14);
                color: {accent};
                border: 1px solid rgba(255, 255, 255, 26);
                border-radius: 10px;
                padding: 4px 11px;
                font-family: "Segoe UI";
                font-size: 12px;
                font-weight: 700;
            }}
            QPushButton#toolBtn, QPushButton#iconBtn, QPushButton#zoomBtn {{
                background-color: rgba(255, 255, 255, 11);
                color: #E8EBF2;
                border: 1px solid rgba(255, 255, 255, 22);
                border-radius: 10px;
                padding: 4px 10px;
                font-family: "Segoe UI";
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton#iconBtn {{
                padding: 0px;
                font-size: 15px;
                font-weight: 700;
                color: {accent};
            }}
            QPushButton#toolBtn:hover, QPushButton#iconBtn:hover, QPushButton#zoomBtn:hover {{
                background-color: rgba(255, 255, 255, 26);
                border-color: {accent};
            }}
            QPushButton#closeBtn {{
                background-color: rgba(255, 82, 82, 30);
                border: 1px solid rgba(255, 82, 82, 85);
                border-radius: 10px;
            }}
            QPushButton#closeBtn:hover {{
                background-color: #FF5252;
                border-color: #FF5252;
            }}
            QComboBox#langCombo {{
                background-color: rgba(255, 255, 255, 11);
                color: #E8EBF2;
                border: 1px solid rgba(255, 255, 255, 22);
                border-radius: 10px;
                padding: 4px 10px;
                font-family: "Segoe UI";
                font-size: 12px;
                font-weight: 600;
            }}
            QComboBox#langCombo:hover {{
                border-color: {accent};
            }}
            QComboBox#langCombo::drop-down {{
                border: none;
                width: 18px;
            }}
            QComboBox#langCombo QAbstractItemView {{
                background-color: #161A24;
                color: #E8EBF2;
                selection-background-color: {accent};
                selection-color: #0E1117;
                border: 1px solid rgba(255, 255, 255, 35);
                outline: 0;
                padding: 4px;
            }}
            """
        )
        self._toast_lbl.setStyleSheet(
            f"""
            QLabel#toastChip {{
                background-color: rgba(16, 19, 28, 238);
                color: #FFFFFF;
                border: 1px solid {accent};
                border-radius: 11px;
                padding: 5px 14px;
                font-family: "Segoe UI";
                font-size: 12px;
                font-weight: 600;
            }}
            """
        )

    def _refresh_toolbar_state(self) -> None:
        self._apply_toolbar_style(ONLINE_ACCENT)

        sec_str = f" · {self._elapsed_ms / 1000.0:.1f}s" if self._elapsed_ms > 0 else ""
        self._mode_btn.setText(f"عدسة Google{sec_str}")

        self._updating_combos = True
        try:
            # Update "auto" label with detected language
            det_name = LANGUAGES.get(self._detected_lang, self._detected_lang.upper())
            self._src_combo.setItemText(0, f"كشف تلقائي ({det_name})")
            src_idx = self._src_combo.findData(self._source_lang)
            if src_idx >= 0:
                self._src_combo.setCurrentIndex(src_idx)

            tgt_idx = self._tgt_combo.findData(self._target_lang)
            if tgt_idx >= 0:
                self._tgt_combo.setCurrentIndex(tgt_idx)
        finally:
            self._updating_combos = False

        if not self._toolbar_custom_pos:
            self._position_toolbar_default()
        else:
            self._toolbar.adjustSize()

    def _position_toolbar_default(self) -> None:
        self._toolbar.adjustSize()
        tw = self._toolbar.sizeHint().width()
        th = self._toolbar.sizeHint().height()
        x = max(12, (self.width() - tw) // 2)
        y = 18
        self._toolbar.setGeometry(x, y, tw, th)
        self._toolbar.raise_()

    def _show_toast(self, text: str, ms: int = 2000) -> None:
        self._toast_lbl.setText(text)
        self._toast_lbl.adjustSize()
        tw = self._toast_lbl.sizeHint().width() + 8
        th = self._toast_lbl.sizeHint().height()
        tx = max(12, (self.width() - tw) // 2)
        ty = self._toolbar.y() + self._toolbar.height() + 10
        self._toast_lbl.setGeometry(tx, ty, tw, th)
        self._toast_lbl.show()
        self._toast_lbl.raise_()
        if ms > 0:
            self._toast_timer.start(ms)
        else:
            self._toast_timer.stop()

    # ---------------- Language Switching ----------------
    def _on_source_changed(self, idx: int) -> None:
        if self._updating_combos or idx < 0:
            return
        code = self._src_combo.itemData(idx)
        if code and code != self._source_lang:
            self._source_lang = code
            self._start_retranslation()

    def _on_target_changed(self, idx: int) -> None:
        if self._updating_combos or idx < 0:
            return
        code = self._tgt_combo.itemData(idx)
        if code and code != self._target_lang:
            self._target_lang = code
            save_lens_settings(target_lang=code)
            self._start_retranslation()

    def _swap_languages(self) -> None:
        if self._worker and self._worker.isRunning():
            return
        old_src = self._detected_lang if self._source_lang == "auto" else self._source_lang
        old_tgt = self._target_lang
        if not old_src or old_src == old_tgt:
            old_src = "en" if old_tgt == "ar" else "ar"
        self._source_lang = old_tgt
        self._target_lang = old_src
        self._detected_lang = old_tgt
        save_lens_settings(target_lang=self._target_lang)
        self._refresh_toolbar_state()
        self._start_retranslation()

    def _start_retranslation(self) -> None:
        if self._worker and self._worker.isRunning():
            return
        self._show_toast("جارٍ إعادة الترجمة عبر عدسة Google...", ms=0)
        self._src_combo.setEnabled(False)
        self._tgt_combo.setEnabled(False)
        self._swap_btn.setEnabled(False)

        self._worker = TranslateWorker(
            TranslationJob(
                service=self._service,
                crop_img=self._crop_img,
                full_img=self._full_img,
                crop_box=self._crop_box,
                target_lang=self._target_lang,
                source_lang=self._source_lang,
            ),
            parent=self,
        )
        self._worker.finished_result.connect(self._on_retranslation_done)
        self._worker.start()

    def _on_retranslation_done(self, result: dict[str, Any]) -> None:
        self._src_combo.setEnabled(True)
        self._tgt_combo.setEnabled(True)
        self._swap_btn.setEnabled(True)

        if not result.get("success", False) or not result.get("overlay_path"):
            err = result.get("error", "تعذرت إعادة الترجمة.")
            self._show_toast(f"{err}", ms=3500)
            self._refresh_toolbar_state()
            return

        new_overlay = result.get("overlay_path")
        new_region = result.get("region_overlay_path")
        for p in (new_overlay, new_region):
            if p and p not in self._temp_files:
                self._temp_files.append(p)

        loaded = self._load_master_image(new_overlay)
        if loaded is not None:
            self._master_translated = loaded
            self._overlay_path = new_overlay
            self._region_overlay_path = new_region
        self._translated_text = result.get("translated_text", "")
        self._elapsed_ms = int(result.get("elapsed_ms", 0))
        det = result.get("detected_language")
        if det and det != "auto":
            self._detected_lang = det
        if self._auto_copy and self._translated_text:
            QApplication.clipboard().setText(self._translated_text)

        self._show_original = False
        self._refresh_toolbar_state()
        self._rebuild_display_pixmap()
        self._show_toast(f"تم التحديث ({self._elapsed_ms / 1000.0:.1f}s)", ms=2200)

    # ---------------- Actions: Peek / Copy / Pin ----------------
    def _set_peek_original(self, show_orig: bool) -> None:
        if self._show_original == show_orig:
            return
        self._show_original = show_orig
        self._rebuild_display_pixmap()
        if show_orig:
            self._show_toast("معاينة الصورة الأصلية", ms=0)
        else:
            self._toast_lbl.hide()

    def _copy_translated_text(self) -> None:
        if self._translated_text:
            QApplication.clipboard().setText(self._translated_text)
            self._show_toast("تم نسخ النص المترجم إلى الحافظة", ms=1800)
        else:
            self._show_toast("لا يوجد نص مترجم للنسخ", ms=1800)

    def _pin_translated_image(self) -> None:
        pin_script = os.path.join(SCRIPTS_DIR, "pin_to_screen.py")
        if not os.path.isfile(pin_script):
            self._show_toast("لم يتم العثور على pin_to_screen.py", ms=2200)
            return

        # Pin cropped translated region in exact screen coordinates if cropped, else full monitor
        try:
            fd, pin_img_path = tempfile.mkstemp(prefix="flx_lens_pin_", suffix=".png")
            os.close(fd)
            if self._crop_box is not None:
                rx, ry, rw, rh = self._crop_box
                region_img = self._master_translated.crop((rx, ry, rx + rw, ry + rh))
                region_img.save(pin_img_path, format="PNG")
                phys_x = self._mon_x + rx
                phys_y = self._mon_y + ry
                phys_w, phys_h = rw, rh
            else:
                self._master_translated.save(pin_img_path, format="PNG")
                phys_x, phys_y = self._mon_x, self._mon_y
                phys_w, phys_h = self._mon_w, self._mon_h

            pyw = _find_pythonw()
            cmd = [
                pyw,
                pin_script,
                pin_img_path,
                "--x",
                str(phys_x),
                "--y",
                str(phys_y),
                "--w",
                str(phys_w),
                "--h",
                str(phys_h),
                "--delete-source",
            ]
            subprocess.Popen(
                cmd,
                cwd=SCRIPTS_DIR,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            self.close()
        except Exception as exc:
            self._show_toast(f"تعذر التثبيت: {exc}", ms=2400)

    # ---------------- Viewport HD Zoom & Pan ----------------
    def _clamp_pan(self) -> None:
        if self._zoom <= 1.001:
            self._zoom = 1.0
            self._pan_x = 0.0
            self._pan_y = 0.0
            return
        min_x = self._mon_w - self._mon_w * self._zoom
        min_y = self._mon_h - self._mon_h * self._zoom
        self._pan_x = max(min_x, min(0.0, self._pan_x))
        self._pan_y = max(min_y, min(0.0, self._pan_y))

    def _rebuild_display_pixmap(self) -> None:
        master = self._full_img if self._show_original else self._master_translated
        if master is None:
            return

        if self._zoom <= 1.001:
            self._zoom = 1.0
            self._pan_x = 0.0
            self._pan_y = 0.0
            self._display_pixmap = pil_to_qpixmap(master, dpr=self._scale)
            self._zoom_btn.hide()
            self.setCursor(Qt.CursorShape.ArrowCursor)
        else:
            self._clamp_pan()
            src_x1 = max(0.0, -self._pan_x / self._zoom)
            src_y1 = max(0.0, -self._pan_y / self._zoom)
            src_x2 = min(float(self._mon_w), (self._mon_w - self._pan_x) / self._zoom)
            src_y2 = min(float(self._mon_h), (self._mon_h - self._pan_y) / self._zoom)

            rendered = master.resize(
                (self._mon_w, self._mon_h),
                resample=Image.Resampling.LANCZOS,
                box=(src_x1, src_y1, src_x2, src_y2),
            )
            try:
                rendered = rendered.filter(ImageFilter.UnsharpMask(radius=1.1, percent=145, threshold=1))
            except Exception:
                pass
            self._display_pixmap = pil_to_qpixmap(rendered, dpr=self._scale)
            self._zoom_btn.setText(f"{int(round(self._zoom * 100))}%")
            self._zoom_btn.show()
            if not self._toolbar_custom_pos:
                self._position_toolbar_default()
            else:
                self._toolbar.adjustSize()
            self.setCursor(Qt.CursorShape.OpenHandCursor)

        self.update()

    def zoom_by(self, delta: float, center_phys_x: float | None = None, center_phys_y: float | None = None) -> None:
        if center_phys_x is None:
            center_phys_x = self._mon_w / 2.0
        if center_phys_y is None:
            center_phys_y = self._mon_h / 2.0

        old_zoom = self._zoom
        new_zoom = max(MIN_ZOOM, min(MAX_ZOOM, round(old_zoom + delta, 2)))
        if abs(new_zoom - old_zoom) < 0.001:
            return

        scale_ratio = new_zoom / old_zoom
        self._zoom = new_zoom
        self._pan_x = center_phys_x - (center_phys_x - self._pan_x) * scale_ratio
        self._pan_y = center_phys_y - (center_phys_y - self._pan_y) * scale_ratio
        self._clamp_pan()
        self._rebuild_display_pixmap()

    def reset_zoom(self) -> None:
        self._zoom = 1.0
        self._pan_x = 0.0
        self._pan_y = 0.0
        self._rebuild_display_pixmap()

    # ---------------- Events ----------------
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#000000"))
        if self._display_pixmap is not None:
            painter.drawPixmap(0, 0, self._display_pixmap)
        painter.end()

    def eventFilter(self, obj, event) -> bool:
        if obj is self._toolbar:
            etype = event.type()
            if etype == event.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                child = self._toolbar.childAt(event.position().toPoint())
                if child is None or isinstance(child, QFrame):
                    self._toolbar_dragging = True
                    self._toolbar_drag_offset = event.position().toPoint()
                    return True
            elif etype == event.Type.MouseMove and self._toolbar_dragging:
                new_pos = self._toolbar.mapToParent(event.position().toPoint()) - self._toolbar_drag_offset
                nx = max(8, min(self.width() - self._toolbar.width() - 8, new_pos.x()))
                ny = max(8, min(self.height() - self._toolbar.height() - 8, new_pos.y()))
                self._toolbar.move(nx, ny)
                self._toolbar_custom_pos = True
                return True
            elif etype == event.Type.MouseButtonRelease and self._toolbar_dragging:
                self._toolbar_dragging = False
                return True
        return super().eventFilter(obj, event)

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        if delta == 0:
            return
        pos = event.position()
        cx = pos.x() * self._scale
        cy = pos.y() * self._scale

        if abs(delta) >= 120:
            steps = int(delta / 120)
            self.zoom_by(0.25 * steps, cx, cy)
            self._wheel_accum = 0
        else:
            self._wheel_accum += delta
            if abs(self._wheel_accum) >= 90:
                direction = 1 if self._wheel_accum > 0 else -1
                count = abs(self._wheel_accum) // 90
                self._wheel_accum = direction * (abs(self._wheel_accum) % 90)
                self.zoom_by(0.25 * direction * count, cx, cy)
        event.accept()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._zoom > 1.0:
            self._dragging = True
            self._drag_last_pos = event.position().toPoint()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        if event.button() == Qt.MouseButton.RightButton:
            self.close()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._dragging and self._zoom > 1.0:
            cur = event.position().toPoint()
            dx = (cur.x() - self._drag_last_pos.x()) * self._scale
            dy = (cur.y() - self._drag_last_pos.y()) * self._scale
            self._drag_last_pos = cur
            self._pan_x += dx
            self._pan_y += dy
            self._clamp_pan()
            self._rebuild_display_pixmap()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            self.setCursor(Qt.CursorShape.OpenHandCursor if self._zoom > 1.0 else Qt.CursorShape.ArrowCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self._zoom < 1.9:
                pos = event.position()
                self.zoom_by(0.75, pos.x() * self._scale, pos.y() * self._scale)
            else:
                self.reset_zoom()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        mods = event.modifiers()

        if key in (Qt.Key.Key_Escape, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.close()
            return
        if key == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._set_peek_original(True)
            return
        if (mods & Qt.KeyboardModifier.ControlModifier) and key == Qt.Key.Key_C:
            self._copy_translated_text()
            return
        if (mods & Qt.KeyboardModifier.ControlModifier) and key == Qt.Key.Key_A:
            if self._zoom > 1.05:
                self.reset_zoom()
            else:
                self.zoom_by(0.75)
            return
        if (mods & Qt.KeyboardModifier.ControlModifier) and key == Qt.Key.Key_0:
            self.reset_zoom()
            return
        if key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self.zoom_by(0.25)
            return
        if key == Qt.Key.Key_Minus:
            self.zoom_by(-0.25)
            return
        if key == Qt.Key.Key_P and not (mods & Qt.KeyboardModifier.ControlModifier):
            self._pin_translated_image()
            return
        if key == Qt.Key.Key_H and not (mods & Qt.KeyboardModifier.ControlModifier):
            self._toolbar_hidden = not self._toolbar_hidden
            self._toolbar.setVisible(not self._toolbar_hidden)
            return
        if self._zoom > 1.0:
            step = 80.0 * self._scale
            if key == Qt.Key.Key_Left:
                self._pan_x += step
                self._rebuild_display_pixmap()
                return
            if key == Qt.Key.Key_Right:
                self._pan_x -= step
                self._rebuild_display_pixmap()
                return
            if key == Qt.Key.Key_Up:
                self._pan_y += step
                self._rebuild_display_pixmap()
                return
            if key == Qt.Key.Key_Down:
                self._pan_y -= step
                self._rebuild_display_pixmap()
                return

        super().keyPressEvent(event)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._set_peek_original(False)
            return
        super().keyReleaseEvent(event)

    def closeEvent(self, event) -> None:
        worker_busy = bool(self._worker and self._worker.isRunning())
        if worker_busy and self._worker is not None:
            try:
                self._worker.finished_result.disconnect()
            except (RuntimeError, TypeError):
                pass
        self._service.close()
        for path in self._temp_files:
            try:
                if path and os.path.exists(path):
                    os.remove(path)
            except OSError:
                pass
        clear_pid_lock()
        super().closeEvent(event)
        if worker_busy:
            os._exit(0)


class LensSessionController:
    """يدير دورة حياة جلسة الترجمة من كبسولة التحميل حتى نافذة العرض الكاملة."""

    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.settings = load_lens_settings()
        self.target_lang = args.target or self.settings["target_lang"]
        self.source_lang = args.source or self.settings["source_lang"]
        self.auto_copy = self.settings["auto_copy"]
        self.mon_rect = (args.mon_rect[0], args.mon_rect[1], args.mon_rect[2], args.mon_rect[3])
        self.temp_files: list[str] = []

        self.full_img = Image.open(args.image).convert("RGBA")
        if args.delete_source:
            self.temp_files.append(args.image)

        self.crop_box: tuple[int, int, int, int] | None = None
        if args.crop:
            cx, cy, cw, ch = args.crop
            cx = max(0, min(self.full_img.width - 1, cx))
            cy = max(0, min(self.full_img.height - 1, cy))
            cw = max(1, min(self.full_img.width - cx, cw))
            ch = max(1, min(self.full_img.height - cy, ch))
            if cw < self.full_img.width or ch < self.full_img.height:
                self.crop_box = (cx, cy, cw, ch)
                self.crop_img = self.full_img.crop((cx, cy, cx + cw, cy + ch))
            else:
                self.crop_img = self.full_img
        else:
            self.crop_img = self.full_img

        self.service = TranslatorService(target_lang=self.target_lang)
        self.status_dlg = FloatingStatusDialog(self.mon_rect)
        self.status_dlg.cancel_requested.connect(self.abort)

        self.overlay_win: LensOverlayWindow | None = None
        self.worker: TranslateWorker | None = None

    def start(self) -> None:
        self.status_dlg.set_loading()
        self.worker = TranslateWorker(
            TranslationJob(
                service=self.service,
                crop_img=self.crop_img,
                full_img=self.full_img,
                crop_box=self.crop_box,
                target_lang=self.target_lang,
                source_lang=self.source_lang,
            )
        )
        self.worker.finished_result.connect(self._on_finished)
        self.worker.start()

    def _on_finished(self, result: dict[str, Any]) -> None:
        if not result.get("success", False) or not result.get("overlay_path"):
            err = result.get("error", "تعذر توليد الصورة المترجمة.")
            self.status_dlg.set_error(err)
            return

        for p in (result.get("overlay_path"), result.get("region_overlay_path")):
            if p and p not in self.temp_files:
                self.temp_files.append(p)

        self.status_dlg.hide()
        self.status_dlg.close()

        session = OverlaySessionData(
            service=self.service,
            full_img=self.full_img,
            crop_img=self.crop_img,
            crop_box=self.crop_box,
            mon_rect=self.mon_rect,
            initial_result=result,
            source_lang=self.source_lang,
            target_lang=result.get("target_language", self.target_lang),
            auto_copy=self.auto_copy,
            temp_files=self.temp_files,
        )
        self.overlay_win = LensOverlayWindow(session)
        self.overlay_win.show_on_target_monitor()

    def abort(self) -> None:
        busy = bool(self.worker and self.worker.isRunning())
        self.status_dlg.hide()
        self.status_dlg.close()
        self.service.close()
        for path in self.temp_files:
            try:
                if path and os.path.exists(path):
                    os.remove(path)
            except OSError:
                pass
        clear_pid_lock()
        if busy:
            os._exit(0)
        QApplication.quit()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="FlxAHK Lens In-Place Screen Translator Overlay")
    parser.add_argument("--image", required=True, help="Full monitor screenshot PNG path")
    parser.add_argument(
        "--mon-rect",
        nargs=4,
        type=int,
        metavar=("X", "Y", "W", "H"),
        required=True,
        help="Target monitor physical bounds",
    )
    parser.add_argument(
        "--crop",
        nargs=4,
        type=int,
        metavar=("CX", "CY", "CW", "CH"),
        default=None,
        help="Optional crop rectangle relative to monitor image",
    )
    parser.add_argument("--target", default=None, help="Target language code (default from INI)")
    parser.add_argument("--source", default=None, help="Source language code (default from INI)")
    parser.add_argument("--delete-source", action="store_true", help="Delete source image on exit")
    return parser.parse_args()


def main() -> int:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

    args = parse_args()
    if not os.path.isfile(args.image):
        return 1

    os.makedirs(TEMP_WORK_DIR, exist_ok=True)
    cleanup_stale_temp_files()
    write_pid_lock()

    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(True)

    controller = LensSessionController(args)
    controller.start()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
