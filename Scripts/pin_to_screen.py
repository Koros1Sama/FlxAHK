"""
pin_to_screen.py — عارض القصاصات المثبّتة العائمة المدمج لـ FlxAHK (بديل كامل لـ ShareX Pin to Screen).

المزايا:
- نافذة عائمة فوق الجميع بدقة 1:1 مع دعم الشاشات المتعددة ومعامل التحجيم (DPI).
- تحريك بالسحب، تكبير/تصغير بعجلة الفأرة، تحكم بالشفافية عبر Ctrl + عجلة الفأرة.
- طيّ/توسيع بالنقر المزدوج، إغلاق بـ Esc أو الزر الأوسط، وشريط أدوات يظهر عند التمرير فقط.
- نسخ للحافظة (Ctrl+C)، حفظ كـ PNG (Ctrl+S)، واستخراج النص مباشرة عبر محرك SilentOCR.
"""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import datetime
import os
import sys
import tempfile

from PySide6.QtCore import QPoint, QRect, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QGuiApplication, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QMenu,
    QPushButton,
    QWidget,
)

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from flx_icons import svg_icon  # noqa: E402

BORDER_PAD = 2
RESIZE_MARGIN = 7
MIN_ZOOM = 0.25
MAX_ZOOM = 4.0
COLLAPSED_W = 196
COLLAPSED_H = 34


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
    except Exception:
        pass
    return 1.0


def place_window_physical(hwnd: int, phys_x: int, phys_y: int) -> None:
    """يحرك النافذة لإحداثيات فيزيائية دقيقة دون تغيير الحجم أو تنشيطها بالقوة."""
    try:
        user32 = ctypes.windll.user32
        user32.SetWindowPos(
            wintypes.HWND(hwnd),
            wintypes.HWND(-1),  # HWND_TOPMOST
            int(phys_x),
            int(phys_y),
            0,
            0,
            0x0001 | 0x0010,  # SWP_NOSIZE | SWP_NOACTIVATE
        )
    except Exception:
        pass


class _PinOcrWorker(QThread):
    finished_text = Signal(str)

    def __init__(self, image: QImage, parent=None):
        super().__init__(parent)
        self._image = image.copy()

    def run(self):
        tmp_path = ""
        text = ""
        try:
            fd, tmp_path = tempfile.mkstemp(prefix="flx_pin_ocr_", suffix=".png")
            os.close(fd)
            if self._image.save(tmp_path, "PNG"):
                import silent_ocr

                text = silent_ocr.perform_ocr(tmp_path) or ""
        except Exception:
            text = ""
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
        self.finished_text.emit(text.strip())


class PinnedClipWindow(QWidget):
    """نافذة قصاصة عائمة تفاعلية مع تحكم كامل بالشفافية والتكبير والحفظ والـ OCR."""

    def __init__(
        self,
        image: QImage,
        orig_rect: tuple[int, int, int, int] | None = None,
        monitor_scale: float | None = None,
        parent=None,
    ):
        super().__init__(parent)
        if image.isNull():
            raise ValueError("صورة فارغة لا يمكن تثبيتها.")

        self._image = image
        self._orig_rect = orig_rect
        if monitor_scale is not None:
            self._base_dpr = max(1.0, float(monitor_scale))
        elif orig_rect is not None:
            cx = orig_rect[0] + (orig_rect[2] // 2)
            cy = orig_rect[1] + (orig_rect[3] // 2)
            self._base_dpr = get_physical_monitor_scale(cx, cy)
        else:
            self._base_dpr = max(1.0, float(self.devicePixelRatioF() or 1.0))

        self._pixmap = QPixmap.fromImage(self._image)
        self._pixmap.setDevicePixelRatio(self._base_dpr)
        self._base_w = max(24, round(self._image.width() / self._base_dpr))
        self._base_h = max(24, round(self._image.height() / self._base_dpr))

        self._zoom = 1.0
        self._opacity = 1.0
        self._show_border = True
        self._always_on_top = True
        self._collapsed = False
        self._hovered = False
        self._drag_offset: QPoint | None = None
        self._resize_edge: str = ""
        self._resize_start_pos: QPoint | None = None
        self._resize_start_geo: QRect | None = None
        self._resize_start_zoom: float = 1.0
        self._ocr_worker: _PinOcrWorker | None = None
        self._toast_text = ""
        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(self._clear_toast)

        self.setWindowTitle("قصاصة مثبّتة — FlxAHK")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMouseTracking(True)
        self._apply_window_flags(show_now=False)

        self._build_hover_toolbar()
        self._update_window_size()

    def _apply_window_flags(self, show_now: bool = True):
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if self._always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        if show_now:
            self.show()

    def _build_hover_toolbar(self):
        self._toolbar = QFrame(self)
        self._toolbar.setObjectName("PinHoverBar")
        self._toolbar.setStyleSheet(
            "#PinHoverBar { background: rgba(20, 24, 36, 232); "
            "border: 1px solid rgba(56, 189, 248, 165); border-radius: 7px; }"
            "QPushButton { background: transparent; border: none; border-radius: 5px; padding: 3px; }"
            "QPushButton:hover { background: rgba(56, 189, 248, 52); }"
        )
        lay = QHBoxLayout(self._toolbar)
        lay.setContentsMargins(4, 3, 4, 3)
        lay.setSpacing(2)

        self._btn_copy = self._make_bar_btn("copy", "#e2e8f0", "نسخ الصورة (Ctrl+C)", self.copy_image)
        self._btn_save = self._make_bar_btn("save", "#38bdf8", "حفظ كـ PNG (Ctrl+S)", self.save_image)
        self._btn_close = self._make_bar_btn("close", "#fda4af", "إغلاق (Esc)", self.close)
        lay.addWidget(self._btn_copy)
        lay.addWidget(self._btn_save)
        lay.addWidget(self._btn_close)
        self._toolbar.adjustSize()
        self._toolbar.hide()

    def _make_bar_btn(self, icon_name: str, color: str, tip: str, slot) -> QPushButton:
        btn = QPushButton(self._toolbar)
        btn.setIcon(svg_icon(icon_name, color, 14))
        btn.setIconSize(QSize(14, 14))
        btn.setFixedSize(22, 22)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setToolTip(tip)
        btn.clicked.connect(slot)
        return btn

    def _pad(self) -> int:
        return BORDER_PAD if self._show_border else 0

    def _update_window_size(self):
        pad = self._pad()
        if self._collapsed:
            self.setFixedSize(COLLAPSED_W, COLLAPSED_H)
            self._toolbar.hide()
            self.update()
            return
        w = max(28, round(self._base_w * self._zoom)) + pad * 2
        h = max(28, round(self._base_h * self._zoom)) + pad * 2
        self.setFixedSize(w, h)
        self._reposition_toolbar()
        self.update()

    def _reposition_toolbar(self):
        if self._collapsed:
            self._toolbar.hide()
            return
        pad = self._pad()
        show_save = self.width() >= 104
        self._btn_save.setVisible(show_save)
        self._toolbar.adjustSize()
        if self.width() < self._toolbar.width() + pad * 2 + 8:
            self._toolbar.hide()
            return
        self._toolbar.move(pad + 6, pad + 6)

    def place_initially(self):
        self.show()
        if self._orig_rect is not None:
            pad_phys = round(self._pad() * self._base_dpr)
            place_window_physical(
                int(self.winId()),
                self._orig_rect[0] - pad_phys,
                self._orig_rect[1] - pad_phys,
            )
            # Re-sync DPR/size if moved onto a secondary monitor with a different scale
            actual_dpr = max(1.0, float(self.devicePixelRatioF() or self._base_dpr))
            if abs(actual_dpr - self._base_dpr) > 0.05:
                self._base_dpr = actual_dpr
                self._pixmap.setDevicePixelRatio(self._base_dpr)
                self._base_w = max(24, round(self._image.width() / self._base_dpr))
                self._base_h = max(24, round(self._image.height() / self._base_dpr))
                self._update_window_size()
                pad_phys = round(self._pad() * self._base_dpr)
                place_window_physical(
                    int(self.winId()),
                    self._orig_rect[0] - pad_phys,
                    self._orig_rect[1] - pad_phys,
                )

    def show_toast(self, message: str, duration_ms: int = 1100):
        self._toast_text = message
        self._toast_timer.start(duration_ms)
        self.update()

    def _clear_toast(self):
        self._toast_text = ""
        self.update()

    def set_zoom(self, zoom: float, anchor_center: bool = True):
        if self._collapsed:
            self._collapsed = False
        old_geo = self.geometry()
        new_zoom = max(MIN_ZOOM, min(MAX_ZOOM, float(zoom)))
        if abs(new_zoom - self._zoom) < 0.005:
            return
        self._zoom = new_zoom
        self._update_window_size()
        if anchor_center and old_geo.width() > 0:
            dx = (old_geo.width() - self.width()) // 2
            dy = (old_geo.height() - self.height()) // 2
            self.move(old_geo.x() + dx, old_geo.y() + dy)
        self.show_toast(f"{round(self._zoom * 100)}%")

    def set_opacity_level(self, opacity: float):
        self._opacity = max(0.25, min(1.0, float(opacity)))
        self.setWindowOpacity(self._opacity)
        self.show_toast(f"الشفافية {round(self._opacity * 100)}%")

    def toggle_border(self):
        self._show_border = not self._show_border
        self._update_window_size()

    def toggle_always_on_top(self):
        pos = self.pos()
        self._always_on_top = not self._always_on_top
        self._apply_window_flags(show_now=True)
        self.move(pos)
        self.show_toast("فوق الجميع" if self._always_on_top else "طبقة عادية")

    def toggle_collapsed(self):
        self._collapsed = not self._collapsed
        self._update_window_size()

    def reset_view(self):
        self._collapsed = False
        self._opacity = 1.0
        self.setWindowOpacity(1.0)
        self._zoom = 1.0
        self._update_window_size()
        self.show_toast("100%")

    def copy_image(self):
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setImage(self._image)
            self.show_toast("تم النسخ للحافظة")

    def save_image(self):
        pics = os.path.join(os.path.expanduser("~"), "Pictures", "FlxScreenshots")
        os.makedirs(pics, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        default_path = os.path.join(pics, f"FlxPin_{stamp}.png")
        out_path, _ = QFileDialog.getSaveFileName(
            self, "حفظ القصاصة كصورة", default_path, "PNG Image (*.png)"
        )
        if out_path:
            if not out_path.lower().endswith(".png"):
                out_path += ".png"
            if self._image.save(out_path, "PNG"):
                self.show_toast("تم الحفظ")
            else:
                self.show_toast("فشل الحفظ")

    def run_ocr(self):
        if self._ocr_worker is not None and self._ocr_worker.isRunning():
            return
        self.show_toast("جارٍ قراءة النص…", 4000)
        worker = _PinOcrWorker(self._image, self)
        worker.finished_text.connect(self._on_ocr_done)
        self._ocr_worker = worker
        worker.start()

    def _on_ocr_done(self, text: str):
        if text:
            cb = QApplication.clipboard()
            if cb is not None:
                cb.setText(text)
            self.show_toast("تم نسخ النص (OCR)", 1600)
        else:
            self.show_toast("لم يُميَّز نص", 1400)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if self._collapsed:
            p.fillRect(self.rect(), QColor("#141824"))
            p.setPen(QPen(QColor("#38bdf8"), 2))
            p.drawRect(self.rect().adjusted(1, 1, -1, -1))
            p.setPen(QColor("#f8fafc"))
            p.drawText(
                self.rect().adjusted(8, 0, -8, 0),
                Qt.AlignmentFlag.AlignCenter,
                f"قصاصة مثبّتة ({self._image.width()}×{self._image.height()})",
            )
            return

        pad = self._pad()
        p.fillRect(self.rect(), QColor("#0f1219"))
        target_rect = QRect(pad, pad, self.width() - pad * 2, self.height() - pad * 2)
        p.drawPixmap(target_rect, self._pixmap)

        if self._show_border:
            border_color = QColor("#38bdf8" if self._hovered else "#263047")
            p.setPen(QPen(border_color, pad))
            half = pad // 2
            p.drawRect(half, half, self.width() - pad, self.height() - pad)

        if self._toast_text:
            fm = p.fontMetrics()
            tw = fm.horizontalAdvance(self._toast_text) + 20
            th = fm.height() + 10
            bx = max(pad + 6, (self.width() - tw) // 2)
            by = max(pad + 6, self.height() - th - pad - 8)
            pill = QRect(bx, by, min(tw, self.width() - 12), th)
            p.setBrush(QColor(20, 24, 36, 232))
            p.setPen(QPen(QColor(56, 189, 248, 195), 1))
            p.drawRoundedRect(pill, 6, 6)
            p.setPen(QColor("#f8fafc"))
            p.drawText(pill, Qt.AlignmentFlag.AlignCenter, self._toast_text)

    def enterEvent(self, event):
        self._hovered = True
        if not self._collapsed:
            self._reposition_toolbar()
            if self.width() >= self._toolbar.width() + self._pad() * 2 + 8:
                self._toolbar.show()
        self.update()
        super().enterEvent(event)

    def _hit_resize_edge(self, pos: QPoint) -> str:
        if self._collapsed:
            return ""
        m = RESIZE_MARGIN
        w, h = self.width(), self.height()
        if w < m * 3 or h < m * 3:
            return ""
        v = "t" if pos.y() < m else ("b" if pos.y() >= h - m else "")
        hz = "l" if pos.x() < m else ("r" if pos.x() >= w - m else "")
        return v + hz

    @staticmethod
    def _cursor_for_edge(edge: str) -> Qt.CursorShape:
        if edge in ("tl", "br"):
            return Qt.CursorShape.SizeFDiagCursor
        if edge in ("tr", "bl"):
            return Qt.CursorShape.SizeBDiagCursor
        if edge in ("l", "r"):
            return Qt.CursorShape.SizeHorCursor
        if edge in ("t", "b"):
            return Qt.CursorShape.SizeVerCursor
        return Qt.CursorShape.ArrowCursor

    def leaveEvent(self, event):
        self._hovered = False
        self._toolbar.hide()
        if not self._resize_edge:
            self.setCursor(Qt.CursorShape.ArrowCursor)
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            edge = self._hit_resize_edge(event.position().toPoint())
            if edge:
                self._resize_edge = edge
                self._resize_start_pos = event.globalPosition().toPoint()
                self._resize_start_geo = QRect(self.geometry())
                self._resize_start_zoom = self._zoom
                self._drag_offset = None
                self._toolbar.hide()
            else:
                self._resize_edge = ""
                self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
        elif event.button() == Qt.MouseButton.MiddleButton:
            self.close()
            event.accept()
        elif event.button() == Qt.MouseButton.RightButton:
            self._show_context_menu(event.globalPosition().toPoint())
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._resize_edge and self._resize_start_pos is not None and self._resize_start_geo is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            delta = event.globalPosition().toPoint() - self._resize_start_pos
            g = self._resize_start_geo
            pad2 = self._pad() * 2
            orig_cw = max(1, g.width() - pad2)
            orig_ch = max(1, g.height() - pad2)

            ratios = []
            if "r" in self._resize_edge:
                ratios.append((orig_cw + delta.x()) / orig_cw)
            elif "l" in self._resize_edge:
                ratios.append((orig_cw - delta.x()) / orig_cw)
            if "b" in self._resize_edge:
                ratios.append((orig_ch + delta.y()) / orig_ch)
            elif "t" in self._resize_edge:
                ratios.append((orig_ch - delta.y()) / orig_ch)

            if ratios:
                # Pick axis with largest relative change for smooth proportional corner drag
                scale_factor = max(ratios, key=lambda r: abs(r - 1.0))
                new_zoom = max(MIN_ZOOM, min(MAX_ZOOM, self._resize_start_zoom * scale_factor))
                if abs(new_zoom - self._zoom) >= 0.005:
                    self._zoom = new_zoom
                    self._update_window_size()
                    new_x = g.right() - self.width() + 1 if "l" in self._resize_edge else g.left()
                    new_y = g.bottom() - self.height() + 1 if "t" in self._resize_edge else g.top()
                    self.move(new_x, new_y)
                    self.show_toast(f"{round(self._zoom * 100)}%", 700)
            event.accept()
            return
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        self.setCursor(self._cursor_for_edge(self._hit_resize_edge(event.position().toPoint())))
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = None
            self._resize_edge = ""
            self._resize_start_pos = None
            self._resize_start_geo = None
            self.setCursor(self._cursor_for_edge(self._hit_resize_edge(event.position().toPoint())))
        super().mouseReleaseEvent(event)

    def closeEvent(self, event):
        if self._ocr_worker is not None and self._ocr_worker.isRunning():
            try:
                self._ocr_worker.finished_text.disconnect(self._on_ocr_done)
            except Exception:
                pass
            self._ocr_worker.quit()
            self._ocr_worker.wait(1500)
        super().closeEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.toggle_collapsed()
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if delta == 0:
            return
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            step = 0.08 if delta > 0 else -0.08
            self.set_opacity_level(self._opacity + step)
        else:
            factor = 1.1 if delta > 0 else (1.0 / 1.1)
            self.set_zoom(self._zoom * factor)
        event.accept()

    def keyPressEvent(self, event):
        key = event.key()
        mods = event.modifiers()
        if key == Qt.Key.Key_Escape:
            self.close()
        elif key == Qt.Key.Key_C and (mods & Qt.KeyboardModifier.ControlModifier):
            self.copy_image()
        elif key == Qt.Key.Key_S and (mods & Qt.KeyboardModifier.ControlModifier):
            self.save_image()
        elif key in (Qt.Key.Key_0, Qt.Key.Key_R):
            self.reset_view()
        elif key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self.set_zoom(self._zoom * 1.1)
        elif key == Qt.Key.Key_Minus:
            self.set_zoom(self._zoom / 1.1)
        else:
            super().keyPressEvent(event)

    def _show_context_menu(self, global_pos: QPoint):
        menu = QMenu(self)
        menu.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        act_copy = QAction(svg_icon("copy", "#e8ebf2", 15), "نسخ الصورة (Ctrl+C)", menu)
        act_copy.triggered.connect(self.copy_image)
        menu.addAction(act_copy)

        act_ocr = QAction(svg_icon("search", "#38bdf8", 15), "استخراج النص (OCR)", menu)
        act_ocr.triggered.connect(self.run_ocr)
        menu.addAction(act_ocr)

        act_save = QAction(svg_icon("save", "#38bdf8", 15), "حفظ كصورة PNG… (Ctrl+S)", menu)
        act_save.triggered.connect(self.save_image)
        menu.addAction(act_save)

        menu.addSeparator()

        zoom_menu = menu.addMenu("نسبة التكبير")
        for pct in (50, 75, 100, 150, 200):
            label = f"{pct}% (الحجم الأصلي)" if pct == 100 else f"{pct}%"
            a = QAction(label, zoom_menu, checkable=True)
            a.setChecked(abs(self._zoom * 100 - pct) < 2)
            a.triggered.connect(lambda _=False, p=pct: self.set_zoom(p / 100.0))
            zoom_menu.addAction(a)

        op_menu = menu.addMenu("الشفافية")
        for pct in (100, 85, 65, 45, 25):
            a = QAction(f"{pct}%", op_menu, checkable=True)
            a.setChecked(abs(self._opacity * 100 - pct) < 3)
            a.triggered.connect(lambda _=False, p=pct: self.set_opacity_level(p / 100.0))
            op_menu.addAction(a)

        act_collapse = QAction(
            "توسيع القصاصة" if self._collapsed else "طيّ القصاصة (نقر مزدوج)", menu
        )
        act_collapse.triggered.connect(self.toggle_collapsed)
        menu.addAction(act_collapse)

        act_border = QAction("إظهار الإطار الذهبي", menu, checkable=True)
        act_border.setChecked(self._show_border)
        act_border.triggered.connect(self.toggle_border)
        menu.addAction(act_border)

        act_top = QAction("إبقاء فوق النوافذ دائماً", menu, checkable=True)
        act_top.setChecked(self._always_on_top)
        act_top.triggered.connect(self.toggle_always_on_top)
        menu.addAction(act_top)

        menu.addSeparator()
        act_close = QAction(svg_icon("close", "#f87171", 15), "إغلاق القصاصة (Esc)", menu)
        act_close.triggered.connect(self.close)
        menu.addAction(act_close)

        menu.exec(global_pos)


def parse_args(argv: list[str] | None = None):
    parser = argparse.ArgumentParser(description="FlxAHK Floating Pin-to-Screen Viewer")
    parser.add_argument("image_path", nargs="?", default="", help="مسار صورة القصاصة")
    parser.add_argument("--clipboard", action="store_true", help="قراءة الصورة من الحافظة")
    parser.add_argument("--x", type=int, default=None, help="إحداثي X الفيزيائي")
    parser.add_argument("--y", type=int, default=None, help="إحداثي Y الفيزيائي")
    parser.add_argument("--w", type=int, default=None, help="العرض الفيزيائي")
    parser.add_argument("--h", type=int, default=None, help="الارتفاع الفيزيائي")
    parser.add_argument("--delete-source", action="store_true", help="حذف الصورة المؤقتة بعد التحميل")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(True)

    img = QImage()
    if args.clipboard:
        cb = app.clipboard()
        if cb is not None:
            img = cb.image()
    elif args.image_path and os.path.isfile(args.image_path):
        img = QImage(args.image_path)

    if args.delete_source and args.image_path and os.path.isfile(args.image_path):
        try:
            os.remove(args.image_path)
        except OSError:
            pass

    if img.isNull():
        return 1

    orig_rect = None
    if args.x is not None and args.y is not None:
        rw = args.w or img.width()
        rh = args.h or img.height()
        orig_rect = (args.x, args.y, rw, rh)

    win = PinnedClipWindow(img, orig_rect=orig_rect)
    win.place_initially()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
