"""
flx_icons.py — مكتبة أيقونات SVG مخصّصة لواجهة FlxAHK (بدون إيموجي).

توفّر رسومات متجهية نظيفة بدقة HiDPI، سواء كـ QIcon/QPixmap مباشرة عبر
QSvgRenderer أو كأصول عالية الدقة لمؤشرات QSS (مربعات الاختيار والأسهم).
"""

from __future__ import annotations

from functools import lru_cache
import hashlib
import os
import tempfile

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_SVG_WRAP = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
    'viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="{sw}" '
    'stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
)

# شعار Flx Studio الرئيسي (برق أزرق سماوي متوهج على بطاقة منتصف الليل بأسلوب Cursor Studio)
BRAND_SVG = """
<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#1b2438"/>
      <stop offset="100%" stop-color="#0f1219"/>
    </linearGradient>
    <linearGradient id="sky" x1="0.15" y1="0" x2="0.85" y2="1">
      <stop offset="0%" stop-color="#7dd3fc"/>
      <stop offset="50%" stop-color="#38bdf8"/>
      <stop offset="100%" stop-color="#58a6ff"/>
    </linearGradient>
  </defs>
  <rect x="4" y="4" width="56" height="56" rx="15" fill="url(#bg)" stroke="#38bdf8" stroke-opacity="0.55" stroke-width="2.2"/>
  <rect x="7" y="7" width="50" height="50" rx="12" fill="none" stroke="#7dd3fc" stroke-opacity="0.18" stroke-width="1.2"/>
  <path d="M35.5 13L19.5 34.5H31L27.5 51L44.5 29.5H33L35.5 13Z" fill="url(#sky)" stroke="#0f1219" stroke-width="1.1" stroke-linejoin="round"/>
</svg>
""".strip()

ICONS: dict[str, str] = {
    "home": (
        '<path d="M3 10.5L12 3l9 7.5V20a1 1 0 0 1-1 1h-5.5v-6.5h-5V21H4a1 1 0 0 1-1-1z"/>'
    ),
    "hotkey": (
        '<rect x="2.5" y="5" width="19" height="14" rx="2.5"/>'
        '<path d="M6.5 9.5h.01M10 9.5h.01M13.5 9.5h.01M17 9.5h.01"/>'
        '<path d="M7.5 14.5h9"/>'
    ),
    "manage": (
        '<line x1="4" y1="6" x2="20" y2="6"/>'
        '<line x1="4" y1="12" x2="20" y2="12"/>'
        '<line x1="4" y1="18" x2="20" y2="18"/>'
        '<circle cx="9" cy="6" r="2" fill="#141824"/>'
        '<circle cx="15" cy="12" r="2" fill="#141824"/>'
        '<circle cx="10" cy="18" r="2" fill="#141824"/>'
    ),
    "sliders": (
        '<line x1="4" y1="6" x2="20" y2="6"/>'
        '<line x1="4" y1="12" x2="20" y2="12"/>'
        '<line x1="4" y1="18" x2="20" y2="18"/>'
        '<circle cx="9" cy="6" r="2" fill="#141824"/>'
        '<circle cx="15" cy="12" r="2" fill="#141824"/>'
        '<circle cx="10" cy="18" r="2" fill="#141824"/>'
    ),
    "expander": (
        '<polygon points="13 2 4 14 11.5 14 10.5 22 20 10 12.5 10 13 2"/>'
    ),
    "settings": (
        '<circle cx="12" cy="12" r="3"/>'
        '<path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06'
        'a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09'
        'A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06'
        'a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09'
        'A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06'
        'a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09'
        'a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06'
        'a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09'
        'a1.65 1.65 0 0 0-1.51 1z"/>'
    ),
    "security": (
        '<path d="M12 2.5l7.5 3.2v5.8c0 4.8-3.2 8.9-7.5 10.2-4.3-1.3-7.5-5.4-7.5-10.2V5.7z"/>'
        '<path d="M9.2 12.2l2 2 3.8-4"/>'
    ),
    "security_off": (
        '<path d="M12 2.5l7.5 3.2v5.8c0 4.8-3.2 8.9-7.5 10.2-4.3-1.3-7.5-5.4-7.5-10.2V5.7z"/>'
        '<path d="M9.5 9.5l5 5M14.5 9.5l-5 5"/>'
    ),
    "help": (
        '<circle cx="12" cy="12" r="9.5"/>'
        '<path d="M9.5 9.2a2.6 2.6 0 0 1 5 .8c0 1.7-2.5 2.2-2.5 3.6"/>'
        '<circle cx="12" cy="17.2" r=".7" fill="currentColor" stroke="none"/>'
    ),
    "search": (
        '<circle cx="11" cy="11" r="7"/>'
        '<line x1="20.5" y1="20.5" x2="16.2" y2="16.2"/>'
    ),
    "refresh": (
        '<path d="M21 4v5h-5"/>'
        '<path d="M3 20v-5h5"/>'
        '<path d="M20.4 9A8.5 8.5 0 0 0 6.3 5.7L3 9m18 6l-3.3 3.3A8.5 8.5 0 0 1 3.6 15"/>'
    ),
    "detect": (
        '<rect x="3" y="6" width="18" height="12" rx="2.5"/>'
        '<path d="M7 10h2m2 0h2m2 0h2M8 14h8"/>'
    ),
    "crosshair": (
        '<circle cx="12" cy="12" r="7.5"/>'
        '<line x1="12" y1="2" x2="12" y2="6"/>'
        '<line x1="12" y1="18" x2="12" y2="22"/>'
        '<line x1="2" y1="12" x2="6" y2="12"/>'
        '<line x1="18" y1="12" x2="22" y2="12"/>'
        '<circle cx="12" cy="12" r="2"/>'
    ),
    "folder": (
        '<path d="M3 6.5A1.5 1.5 0 0 1 4.5 5H9l2 2h8.5A1.5 1.5 0 0 1 21 8.5v9A1.5 1.5 0 0 1 19.5 19h-15A1.5 1.5 0 0 1 3 17.5z"/>'
    ),
    "app": (
        '<rect x="3" y="4" width="18" height="16" rx="2.5"/>'
        '<line x1="3" y1="9" x2="21" y2="9"/>'
        '<path d="M7 6.5h.01M10 6.5h.01"/>'
    ),
    "file": (
        '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/>'
        '<polyline points="14 3 14 8 19 8"/>'
        '<line x1="9" y1="13" x2="15" y2="13"/>'
        '<line x1="9" y1="16.5" x2="13" y2="16.5"/>'
    ),
    "terminal": (
        '<rect x="3" y="4" width="18" height="16" rx="2.5"/>'
        '<polyline points="7.5 10 10.5 12.5 7.5 15"/>'
        '<line x1="12.5" y1="15" x2="16.5" y2="15"/>'
    ),
    "message": (
        '<path d="M4 5.5h16a1.5 1.5 0 0 1 1.5 1.5v8.5A1.5 1.5 0 0 1 20 17H9l-4.5 3.5V17H4A1.5 1.5 0 0 1 2.5 15.5V7A1.5 1.5 0 0 1 4 5.5z"/>'
        '<line x1="7" y1="10" x2="17" y2="10"/>'
        '<line x1="7" y1="13.2" x2="13" y2="13.2"/>'
    ),
    "code": (
        '<polyline points="8.5 7 3.5 12 8.5 17"/>'
        '<polyline points="15.5 7 20.5 12 15.5 17"/>'
        '<line x1="13.5" y1="5.5" x2="10.5" y2="18.5"/>'
    ),
    "script": (
        '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/>'
        '<polyline points="14 3 14 8 19 8"/>'
        '<polyline points="10 13 8 15 10 17"/>'
        '<polyline points="14 13 16 15 14 17"/>'
    ),
    "plus": '<line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/>',
    "edit": (
        '<path d="M12 20h9"/>'
        '<path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7.5 18.5 3 20l1.5-4.5z"/>'
    ),
    "trash": (
        '<polyline points="4 7 20 7"/>'
        '<path d="M9 7V4.5A1.5 1.5 0 0 1 10.5 3h3A1.5 1.5 0 0 1 15 4.5V7"/>'
        '<path d="M6 7l1 13a1.5 1.5 0 0 0 1.5 1.5h7A1.5 1.5 0 0 0 17 20l1-13"/>'
        '<line x1="10" y1="11" x2="10" y2="17"/>'
        '<line x1="14" y1="11" x2="14" y2="17"/>'
    ),
    "export": (
        '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>'
        '<polyline points="16.5 8.5 12 4 7.5 8.5"/>'
        '<line x1="12" y1="4" x2="12" y2="15"/>'
    ),
    "import": (
        '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>'
        '<polyline points="7.5 10.5 12 15 16.5 10.5"/>'
        '<line x1="12" y1="4" x2="12" y2="15"/>'
    ),
    "play": '<polygon points="7 5 19 12 7 19 7 5"/>',
    "save": (
        '<path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/>'
        '<polyline points="17 21 17 13 7 13 7 21"/>'
        '<polyline points="7 3 7 8 15 8"/>'
    ),
    "reset": (
        '<path d="M3 7v6h6"/>'
        '<path d="M21 17a9 9 0 0 0-15.4-6.4L3 13"/>'
    ),
    "copy": (
        '<rect x="9" y="9" width="11" height="11" rx="2"/>'
        '<path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>'
    ),
    "check": '<polyline points="4.5 12.5 9.5 17.5 19.5 7"/>',
    "close": '<line x1="6" y1="6" x2="18" y2="18"/><line x1="18" y1="6" x2="6" y2="18"/>',
    "pin": '<path d="M12 17v5"/><path d="M9 3h6l-1 6 3 3v2H7v-2l3-3z"/>',
    "chevron_down": '<polyline points="6 9 12 15 18 9"/>',
    "chevron_up": '<polyline points="18 15 12 9 6 15"/>',
    "layers": (
        '<polygon points="12 3 21 7.5 12 12 3 7.5 12 3"/>'
        '<polyline points="3 12 12 16.5 21 12"/>'
        '<polyline points="3 16.5 12 21 21 16.5"/>'
    ),
    "log": (
        '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/>'
        '<polyline points="14 3 14 8 19 8"/>'
        '<line x1="8" y1="12" x2="16" y2="12"/>'
        '<line x1="8" y1="16" x2="14" y2="16"/>'
    ),
    "drag_drop": (
        '<path d="M12 16V4"/>'
        '<polyline points="8 8 12 4 16 8"/>'
        '<path d="M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"/>'
    ),
    "dot": '<circle cx="12" cy="12" r="5" fill="{color}" stroke="none"/>',
}


def build_svg_bytes(name: str, color: str = "#e8ebf2", stroke_width: float = 1.9) -> bytes:
    """يبني بايتات SVG ملوّنة لأي أيقونة مسجّلة."""
    if name == "brand":
        return BRAND_SVG.encode("utf-8")
    body = ICONS.get(name, ICONS["dot"]).replace("{color}", color)
    svg = _SVG_WRAP.format(size=24, color=color, sw=stroke_width, body=body)
    return svg.replace('fill="currentColor"', f'fill="{color}"').encode("utf-8")


@lru_cache(maxsize=256)
def svg_pixmap(
    name: str,
    color: str = "#e8ebf2",
    size: int = 18,
    scale: int = 2,
    stroke_width: float = 1.9,
) -> QPixmap:
    """يرسم أيقونة SVG إلى QPixmap بدقة HiDPI واضحة بدون بكسلة."""
    px_size = max(8, size * scale)
    renderer = QSvgRenderer(QByteArray(build_svg_bytes(name, color, stroke_width)))
    image = QImage(px_size, px_size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    renderer.render(painter, QRectF(0, 0, px_size, px_size))
    painter.end()
    pixmap = QPixmap.fromImage(image)
    pixmap.setDevicePixelRatio(float(scale))
    return pixmap


def svg_icon(
    name: str,
    color: str = "#9ca3b5",
    size: int = 18,
    active_color: str | None = None,
    disabled_color: str = "#4f5666",
    stroke_width: float = 1.9,
) -> QIcon:
    """يبني QIcon من أيقونة SVG مع دعم حالتي التحديد والتعطيل."""
    icon = QIcon()
    normal_pm = svg_pixmap(name, color, size, 2, stroke_width)
    icon.addPixmap(normal_pm, QIcon.Mode.Normal, QIcon.State.Off)
    on_pm = (
        svg_pixmap(name, active_color, size, 2, stroke_width)
        if active_color
        else normal_pm
    )
    icon.addPixmap(on_pm, QIcon.Mode.Normal, QIcon.State.On)
    icon.addPixmap(on_pm, QIcon.Mode.Selected, QIcon.State.On)
    icon.addPixmap(on_pm, QIcon.Mode.Active, QIcon.State.On)
    dis_pm = svg_pixmap(name, disabled_color, size, 2, stroke_width)
    icon.addPixmap(dis_pm, QIcon.Mode.Disabled, QIcon.State.Off)
    icon.addPixmap(dis_pm, QIcon.Mode.Disabled, QIcon.State.On)
    return icon


def render_brand_icon() -> QIcon:
    """شعار FlxAHK متعدد المقاسات لشريط العنوان وجوار النظام."""
    icon = QIcon()
    for sz in (16, 20, 24, 32, 48, 64):
        icon.addPixmap(svg_pixmap("brand", size=sz, scale=1), QIcon.Mode.Normal, QIcon.State.Off)
    return icon


def ensure_qss_assets() -> dict[str, str]:
    """يولّد صور PNG دقيقة من الـ SVG لاستخدامها في مؤشرات QSS (Checkbox/Radio/ComboBox)."""
    base = os.path.join(
        os.environ.get("LOCALAPPDATA") or tempfile.gettempdir(),
        "FlxAHK",
        "qss_icons_v3",
    )
    os.makedirs(base, exist_ok=True)
    specs = {
        "CHECK_DARK_PNG": ("check", "#0f1219", 14, 2.6),
        "CHECK_WHITE_PNG": ("check", "#ffffff", 14, 2.6),
        "CHECK_GOLD_PNG": ("check", "#38bdf8", 14, 2.5),
        "CHEVRON_DOWN_PNG": ("chevron_down", "#9ba6bc", 14, 2.1),
        "CHEVRON_UP_PNG": ("chevron_up", "#9ba6bc", 14, 2.1),
        "CHEVRON_DOWN_GOLD_PNG": ("chevron_down", "#38bdf8", 14, 2.2),
        "RADIO_DOT_PNG": ("dot", "#ffffff", 12, 1.0),
    }
    paths: dict[str, str] = {}
    for key, (name, color, size, sw) in specs.items():
        svg_data = build_svg_bytes(name, color, stroke_width=sw)
        digest = hashlib.md5(svg_data + f"_{size}".encode()).hexdigest()[:10]
        out_path = os.path.join(base, f"{key.lower()}_{digest}.png")
        if not os.path.exists(out_path):
            pm = svg_pixmap(name, color, size=size, scale=2, stroke_width=sw)
            pm.save(out_path, "PNG")
        paths[key] = out_path.replace("\\", "/")
    return paths


def clear_cache():
    """تفريغ كاش الأيقونات عند الحاجة للاختبار."""
    svg_pixmap.cache_clear()


__all__ = [
    "ICONS",
    "BRAND_SVG",
    "build_svg_bytes",
    "svg_pixmap",
    "svg_icon",
    "render_brand_icon",
    "ensure_qss_assets",
    "QSize",
]
