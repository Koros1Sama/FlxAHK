"""
lens_engine.py — محرك الترجمة البصرية فوق الصورة لـ FlxAHK (Google Lens).

يجمع بين:
- محرك chrome-lens-py[rtl] مع الترقيعات الأربعة (دقة 4K وجودة 92، أخذ عينة لون الخلفية الحقيقي،
  إصلاح قصّ نصوص RTL عند التوسّع، والحفاظ على محاذاة الصفحة الأصلية).
- دمج المنطقة المحددة المترجمة بدقة 1:1 في موضعها الأصلي فوق لقطة الشاشة الكاملة.
"""

from __future__ import annotations

import asyncio
import configparser
import io
import math
import os
import re
import tempfile
import threading
import time
from typing import Any

from PIL import Image, ImageDraw, ImageStat

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
SETTINGS_INI_PATH = os.path.join(SCRIPTS_DIR, "LensTranslate.ini")
TEMP_WORK_DIR = os.path.join(tempfile.gettempdir(), "flx_lens_translate")

LANGUAGES: dict[str, str] = {
    "auto": "كشف تلقائي",
    "ar": "العربية",
    "en": "English",
    "fr": "Français",
    "es": "Español",
    "tr": "Türkçe",
    "de": "Deutsch",
    "ru": "Русский",
    "ur": "اردو",
    "fa": "فارسی",
    "zh": "中文",
    "ja": "日本語",
}

TARGET_LANGUAGE_CODES: list[str] = [
    "ar", "en", "fr", "es", "tr", "de", "ru", "ur", "fa", "zh", "ja"
]

SOURCE_LANGUAGE_CODES: list[str] = ["auto"] + TARGET_LANGUAGE_CODES

_PATCHES_APPLIED = False
_PATCH_LOCK = threading.Lock()


def load_lens_settings() -> dict[str, Any]:
    """يقرأ إعدادات عدسة الترجمة من Scripts/LensTranslate.ini."""
    defaults: dict[str, Any] = {
        "target_lang": "ar",
        "source_lang": "auto",
        "auto_copy": True,
    }
    if not os.path.isfile(SETTINGS_INI_PATH):
        return defaults

    cfg = configparser.ConfigParser()
    try:
        cfg.read(SETTINGS_INI_PATH, encoding="utf-8-sig")
        if cfg.has_section("Settings"):
            sec = cfg["Settings"]
            tgt = sec.get("TargetLang", "ar").strip().lower()
            src = sec.get("SourceLang", "auto").strip().lower()
            auto_copy = sec.get("AutoCopy", "1").strip().lower() in ("1", "true", "yes")
            if tgt in TARGET_LANGUAGE_CODES:
                defaults["target_lang"] = tgt
            if src in SOURCE_LANGUAGE_CODES:
                defaults["source_lang"] = src
            defaults["auto_copy"] = auto_copy
    except (OSError, configparser.Error):
        pass
    return defaults


def cleanup_stale_temp_files(max_age_sec: float = 3600.0) -> None:
    """يزيل الملفات المؤقتة القديمة المتبقية في مجلد العمل المؤقت."""
    if not os.path.isdir(TEMP_WORK_DIR):
        return
    cutoff = time.time() - max_age_sec
    try:
        for entry in os.scandir(TEMP_WORK_DIR):
            if entry.is_file() and entry.stat().st_mtime < cutoff:
                try:
                    os.remove(entry.path)
                except OSError:
                    pass
    except OSError:
        pass


def save_lens_settings(
    target_lang: str | None = None,
    source_lang: str | None = None,
    auto_copy: bool | None = None,
) -> None:
    """يحفظ إعدادات عدسة الترجمة في Scripts/LensTranslate.ini."""
    cur = load_lens_settings()
    if target_lang in TARGET_LANGUAGE_CODES:
        cur["target_lang"] = target_lang
    if source_lang in SOURCE_LANGUAGE_CODES:
        cur["source_lang"] = source_lang
    if auto_copy is not None:
        cur["auto_copy"] = bool(auto_copy)

    cfg = configparser.ConfigParser()
    cfg["Settings"] = {
        "TargetLang": cur["target_lang"],
        "SourceLang": cur["source_lang"],
        "AutoCopy": "1" if cur["auto_copy"] else "0",
    }
    try:
        with open(SETTINGS_INI_PATH, "w", encoding="utf-8") as f:
            cfg.write(f)
    except OSError:
        pass


def _sample_canvas_colors(canvas: Image.Image, x1: int, y1: int, x2: int, y2: int):
    """Samples true border background color and contrasting foreground color from canvas."""
    w, h = canvas.size
    bx1, by1 = max(0, x1 - 3), max(0, y1 - 3)
    bx2, by2 = min(w, x2 + 3), min(h, y2 + 3)

    ring_samples = []
    rgb = canvas.convert("RGB")
    if by1 < y1:
        ring_samples.append(rgb.crop((bx1, by1, bx2, y1)))
    if y2 < by2:
        ring_samples.append(rgb.crop((bx1, y2, bx2, by2)))
    if bx1 < x1:
        ring_samples.append(rgb.crop((bx1, max(0, y1), x1, min(h, y2))))
    if x2 < bx2:
        ring_samples.append(rgb.crop((x2, max(0, y1), bx2, min(h, y2))))

    bg_rgb = None
    max_std = 99.0
    if ring_samples:
        pixels = []
        for crop_im in ring_samples:
            pixels.extend(crop_im.getdata())
        if pixels:
            rs = sorted(p[0] for p in pixels)
            gs = sorted(p[1] for p in pixels)
            bs = sorted(p[2] for p in pixels)
            mid = len(pixels) // 2
            bg_rgb = (rs[mid], gs[mid], bs[mid])
            n = len(pixels)
            mean_r = sum(rs) / n
            mean_g = sum(gs) / n
            mean_b = sum(bs) / n
            var_r = sum((v - mean_r) ** 2 for v in rs) / n
            var_g = sum((v - mean_g) ** 2 for v in gs) / n
            var_b = sum((v - mean_b) ** 2 for v in bs) / n
            max_std = max(var_r, var_g, var_b) ** 0.5

    if bg_rgb is None:
        bg_rgb = (255, 255, 255)
    lum = 0.299 * bg_rgb[0] + 0.587 * bg_rgb[1] + 0.114 * bg_rgb[2]
    fg_rgb = (15, 15, 15) if lum > 135 else (245, 245, 245)
    return bg_rgb + (255,), fg_rgb + (255,), max_std


def _apply_clean_renderer_patches() -> None:
    """
    Patches chrome-lens-py upload quality and text renderer lazily:
    1. Prevents downscaling 1080p/1440p/4K screens and raises JPEG quality to 92.
    2. Samples true canvas border colors for uniform backgrounds to avoid smudge boxes.
    3. Fixes chrome_lens_py RTL clipping bug when grow=True widens text beyond the original box.
    4. Two-pass erase-then-draw for multi-line paragraphs & fallback for skipped paragraphs.
    """
    global _PATCHES_APPLIED
    with _PATCH_LOCK:
        if _PATCHES_APPLIED:
            return

        import chrome_lens_py.api as lens_api
        import chrome_lens_py.constants as lens_const
        import chrome_lens_py.core.image_processor as lens_img_proc
        import chrome_lens_py.core.text_renderer as tr

        try:
            lens_const.DEFAULT_IMAGE_MAX_WIDTH = 3840
            lens_const.DEFAULT_IMAGE_MAX_HEIGHT = 3840
            lens_const.DEFAULT_IMAGE_MAX_AREA = 8500000
            lens_const.DEFAULT_IMAGE_JPEG_QUALITY = 92

            lens_img_proc.DEFAULT_IMAGE_MAX_WIDTH = 3840
            lens_img_proc.DEFAULT_IMAGE_MAX_HEIGHT = 3840
            lens_img_proc.DEFAULT_IMAGE_MAX_AREA = 8500000
            lens_img_proc.DEFAULT_IMAGE_JPEG_QUALITY = 92

            lens_img_proc.encode_image_for_api.__defaults__ = (
                92,
                lens_const.DEFAULT_IMAGE_WEBP_QUALITY,
                lens_const.DEFAULT_ALPHA_MODE,
            )
            lens_img_proc._resize_and_serialize_pil_image.__defaults__ = (92,)
            lens_img_proc.prepare_image.__defaults__ = (
                None,
                True,
                92,
                lens_const.DEFAULT_IMAGE_WEBP_QUALITY,
                lens_const.DEFAULT_ALPHA_MODE,
            )
        except Exception:
            pass

        def clean_draw_background(canvas, tline, box_w, box_h, cx, cy, deg, aspect) -> bool:
            bg_rgba = (255, 255, 255, 255)
            if tline.HasField("style") and tline.style.background_primary_color:
                bg_rgba = tr._argb_to_rgba(tline.style.background_primary_color)
                if bg_rgba[3] == 0:
                    bg_rgba = (bg_rgba[0], bg_rgba[1], bg_rgba[2], 255)

            sampled_bg, _, border_std = _sample_canvas_colors(
                canvas,
                int(round(cx - box_w / 2.0)),
                int(round(cy - box_h / 2.0)),
                int(round(cx + box_w / 2.0)),
                int(round(cy + box_h / 2.0)),
            )
            if abs(deg) < 1.5 and border_std < 12.0:
                bg_rgba = sampled_bg

            is_bright = bg_rgba[0] > 195 and bg_rgba[1] > 195 and bg_rgba[2] > 195
            if is_bright and border_std < 14.0:
                fill = Image.new(
                    "RGBA",
                    (max(1, round(box_w) + 6), max(1, round(box_h) + 4)),
                    bg_rgba,
                )
                tr._paste_rotated(canvas, fill, cx, cy, deg)
                return False

            if tline.HasField("background_image_data"):
                try:
                    bgd = tline.background_image_data
                    pad_w = bgd.horizontal_padding * box_h / aspect
                    pad_h = bgd.vertical_padding * box_h
                    patch_w = max(1, round(box_w + pad_w))
                    patch_h = max(1, round(box_h + pad_h))
                    patch = Image.open(io.BytesIO(bgd.background_image)).convert("RGBA")

                    stat = ImageStat.Stat(patch.convert("RGB"))
                    if max(stat.stddev) < 14.0:
                        fill = Image.new(
                            "RGBA",
                            (max(1, round(box_w) + 6), max(1, round(box_h) + 4)),
                            bg_rgba,
                        )
                        tr._paste_rotated(canvas, fill, cx, cy, deg)
                        return False

                    patch = patch.resize((patch_w, patch_h), Image.Resampling.BILINEAR)
                    tr._paste_rotated(canvas, patch, cx, cy, deg)
                    return True
                except Exception:
                    pass

            fill = Image.new("RGBA", (max(1, round(box_w) + 6), max(1, round(box_h) + 4)), bg_rgba)
            tr._paste_rotated(canvas, fill, cx, cy, deg)
            return False

        def layout_preserving_alignment(scene, data, is_rtl: bool) -> str:
            if scene.text_align != "auto":
                return scene.text_align
            align = tr._ALIGNMENT.get(data.alignment, "left")
            src_lang = (getattr(data, "source_language", "") or "").split("-")[0].lower()
            if src_lang in tr.RTL_LANGUAGES and align == "left":
                align = "right"
            return align

        def safe_render_text_block(
            lines,
            font,
            box_w: float,
            box_h: float,
            fill,
            outline: int,
            outline_color,
            align: str,
            grow: bool = False,
        ) -> Image.Image:
            ascent, descent = font.getmetrics()
            em = ascent + descent
            tile_w, tile_h = max(1, round(box_w)), max(1, round(box_h))
            ox = oy = 0.0
            edge = 2 * outline + 2
            if grow:
                widest = max((font.getlength(line) for line in lines), default=0.0)
                need_w, need_h = math.ceil(widest) + edge, len(lines) * em + edge
                if need_w > tile_w:
                    if align in ("left", "right"):
                        tile_w = max(need_w, math.ceil(2.0 * (widest + edge) - box_w))
                        ox = (tile_w - box_w) / 2.0
                    else:
                        tile_w = need_w
                        ox = (tile_w - box_w) / 2.0
                if need_h > tile_h:
                    tile_h = need_h
                    oy = (tile_h - box_h) / 2.0

            tile = Image.new("RGBA", (tile_w, tile_h), (0, 0, 0, 0))
            draw = ImageDraw.Draw(tile)

            y = oy + (box_h - len(lines) * em) / 2
            for line in lines:
                advance = font.getlength(line)
                if grow and tile_w > round(box_w):
                    if align == "center":
                        raw_x = (float(tile_w) - advance) / 2.0
                    else:
                        raw_x = ox + tr._align_x(align, box_w, advance)
                    draw_x = max(float(edge // 2), min(float(tile_w) - advance - edge // 2, raw_x))
                else:
                    draw_x = ox + tr._align_x(align, box_w, advance)
                font.draw(
                    draw,
                    (draw_x, y),
                    line,
                    fill,
                    stroke_width=outline if outline_color else 0,
                    stroke_fill=outline_color,
                )
                y += em
            return tile

        def safe_paste_rotated(canvas: Image.Image, tile: Image.Image, cx: float, cy: float, deg: float):
            if deg:
                tile = tile.rotate(deg, expand=True, resample=Image.Resampling.BICUBIC)
            px = round(cx - tile.width / 2)
            py = round(cy - tile.height / 2)
            bbox = tile.getbbox()
            if bbox is not None:
                c_left, c_top, c_right, c_bot = bbox
                if c_right - c_left <= canvas.width - 4:
                    if px + c_right > canvas.width - 2:
                        px = (canvas.width - 2) - c_right
                    if px + c_left < 2:
                        px = 2 - c_left
                if c_bot - c_top <= canvas.height - 4:
                    if py + c_bot > canvas.height - 2:
                        py = (canvas.height - 2) - c_bot
                    if py + c_top < 2:
                        py = 2 - c_top
            tr.composite(canvas, tile, px, py)

        orig_render_paragraph = tr._render_paragraph

        def _should_skip_source_paragraph(paragraph, data) -> bool:
            src_text = " ".join(
                "".join(w.plain_text + w.text_separator for w in ln.words).strip()
                for ln in paragraph.lines
            ).strip()
            if not src_text:
                return False
            tgt_base = (getattr(data, "target_language", "") or "").split("-")[0].lower()
            src_base = (getattr(data, "source_language", "") or "").split("-")[0].lower()
            if (
                tgt_base == "ar"
                and any("\u0600" <= c <= "\u06FF" for c in src_text)
                and not re.search(r"[A-Za-z]{2,}", src_text)
            ):
                return True
            if len(paragraph.lines) == 1 and re.search(
                r"\.(pdf|png|jpg|jpeg|py|dart|exe|zip|txt|json|html|css|js)\b",
                src_text,
                re.IGNORECASE,
            ):
                return True
            alpha_only = re.sub(r"[^A-Za-z\u0600-\u06FF]+", "", src_text)
            major_langs = {"en", "ar", "fr", "es", "de", "tr", "ru", "zh", "ja", "it", "pt"}
            if len(alpha_only) <= 2 and (
                any(ch in src_text for ch in ("<", ">", "^", "|", "×"))
                or (src_base and src_base not in major_langs and src_base != tgt_base)
            ):
                return True
            return False

        def resilient_render_paragraph(scene, index: int, paragraph, data) -> int:
            if _should_skip_source_paragraph(paragraph, data):
                return 0

            if len(data.line) == len(paragraph.lines):
                vertical = data.writing_direction == tr._WRITING_DIRECTION_TOP_TO_BOTTOM
                use_hull = scene.draw_background and scene.erase_mode == "hull"
                if vertical or use_hull or len(data.line) <= 1 or not scene.draw_background:
                    return orig_render_paragraph(scene, index, paragraph, data)

                is_rtl = (
                    data.writing_direction == tr._WRITING_DIRECTION_RTL
                    or data.target_language.split("-")[0].lower() in tr.RTL_LANGUAGES
                )
                align = tr._paragraph_alignment(scene, data, is_rtl)

                line_texts = []
                for li in range(len(data.line)):
                    tline = data.line[li]
                    next_line = data.line[li + 1] if li + 1 < len(data.line) else None
                    line_texts.append(tr.build_line_text(data.translation, tline, next_line))

                inpainted = []
                for li in range(len(data.line)):
                    tline = data.line[li]
                    box = paragraph.lines[li].geometry.bounding_box
                    box_w, box_h = box.width * scene.width, box.height * scene.height
                    if box_w < 1 or box_h < 1:
                        inpainted.append(False)
                        continue
                    deg = -math.degrees(box.rotation_z)
                    cx, cy = box.center_x * scene.width, box.center_y * scene.height
                    inpainted.append(
                        tr._draw_background(scene.canvas, tline, box_w, box_h, cx, cy, deg, scene.aspect)
                    )

                non_empty_indices = [li for li, lt in enumerate(line_texts) if lt.strip()]
                use_para_block_rtl = (
                    is_rtl
                    and align == "left"
                    and len(non_empty_indices) > 1
                    and paragraph.HasField("geometry")
                )

                block_right_x = None
                uniform_sizes = {}
                if use_para_block_rtl:
                    pbox = paragraph.geometry.bounding_box
                    p_right_x = (pbox.center_x + pbox.width / 2.0) * scene.width
                    line_infos = []
                    for li in non_empty_indices:
                        box = paragraph.lines[li].geometry.bounding_box
                        bw, bh = box.width * scene.width, box.height * scene.height
                        deg = -math.degrees(box.rotation_z)
                        if bw < 1 or bh < 1 or abs(deg) >= 1.5:
                            continue
                        lx1 = box.center_x * scene.width - bw / 2.0
                        full_w = max(bw, p_right_x - lx1)
                        shaped = tr.shape_for_display(line_texts[li], is_rtl)
                        plan = tr.FontPlan.resolve(shaped, scene.font_path)
                        _, fsz = tr.fit_font_size(shaped, plan, full_w, bh)
                        fsz = max(scene.floor, fsz)
                        line_infos.append((li, lx1, full_w, bh, shaped, plan, fsz))
                    if line_infos:
                        common_fsz = max(scene.floor, min(info[6] for info in line_infos))
                        p_left_x = min(info[1] for info in line_infos)
                        widest_w = 0.0
                        for li, lx1, full_w, bh, shaped, plan, _ in line_infos:
                            sized = plan.at(common_fsz)
                            widest_w = max(widest_w, sized.getlength(shaped))
                            uniform_sizes[li] = (sized, common_fsz, shaped)
                        block_right_x = min(p_right_x, p_left_x + widest_w)

                drawn = 0
                for li in range(len(data.line)):
                    tline = data.line[li]
                    box = paragraph.lines[li].geometry.bounding_box
                    box_w, box_h = box.width * scene.width, box.height * scene.height
                    if box_w < 1 or box_h < 1:
                        continue
                    text = line_texts[li]
                    if not text.strip():
                        continue
                    text = tr.shape_for_display(text, is_rtl)
                    text_color = tr._argb_to_rgba(tline.style.text_color)
                    outline_color = (
                        tr._argb_to_rgba(tline.style.background_primary_color)
                        if inpainted[li]
                        else None
                    )
                    cx = box.center_x * scene.width
                    cy = box.center_y * scene.height
                    deg = -math.degrees(box.rotation_z)

                    if use_para_block_rtl and abs(deg) < 1.5 and block_right_x is not None and li in uniform_sizes:
                        sized, fsz, shaped_u = uniform_sizes[li]
                        line_left_x = cx - box_w / 2.0
                        avail_w = max(1.0, block_right_x - line_left_x)
                        cx = line_left_x + avail_w / 2.0
                        outline_w = tr.outline_px(fsz, scene.outline_scale) if outline_color else 0
                        tile = tr._render_line_tile(
                            shaped_u,
                            sized,
                            avail_w,
                            box_h,
                            text_color,
                            outline_w,
                            outline_color,
                            "right",
                            grow=(sized.getlength(shaped_u) > avail_w),
                        )
                    else:
                        plan = tr.FontPlan.resolve(text, scene.font_path)
                        tile = tr._render_horizontal(
                            scene, text, plan, box_w, box_h, text_color, outline_color, align
                        )

                    tr._paste_rotated(scene.canvas, tile, cx, cy, deg)
                    drawn += 1
                return drawn

            if not data.translation or not data.translation.strip():
                return 0

            is_rtl = (
                data.writing_direction == tr._WRITING_DIRECTION_RTL
                or data.target_language.split("-")[0].lower() in tr.RTL_LANGUAGES
            )
            align = tr._paragraph_alignment(scene, data, is_rtl)

            if scene.draw_background:
                if data.line:
                    tr._erase_text_area(scene.canvas, paragraph, data, max(0.35, scene.hull_padding))
                else:
                    for sline in paragraph.lines:
                        if not sline.HasField("geometry"):
                            continue
                        box = sline.geometry.bounding_box
                        bw, bh = box.width * scene.width, box.height * scene.height
                        if bw < 1 or bh < 1:
                            continue
                        sx1 = int(round(box.center_x * scene.width - bw / 2.0))
                        sy1 = int(round(box.center_y * scene.height - bh / 2.0))
                        sx2 = int(round(box.center_x * scene.width + bw / 2.0))
                        sy2 = int(round(box.center_y * scene.height + bh / 2.0))
                        bg_c, _, _ = _sample_canvas_colors(scene.canvas, sx1, sy1, sx2, sy2)
                        fill = Image.new("RGBA", (max(1, round(bw) + 4), max(1, round(bh) + 4)), bg_c)
                        tr._paste_rotated(
                            scene.canvas,
                            fill,
                            box.center_x * scene.width,
                            box.center_y * scene.height,
                            -math.degrees(box.rotation_z),
                        )

            if paragraph.HasField("geometry"):
                return tr._render_reflow_paragraph(scene, paragraph, data, align, is_rtl, use_hull=True)
            return 0

        try:
            tr._paragraph_alignment = layout_preserving_alignment
            tr._draw_background = clean_draw_background
            tr._render_text_block = safe_render_text_block
            tr._paste_rotated = safe_paste_rotated
            tr._render_paragraph = resilient_render_paragraph
        except Exception:
            pass

        _PATCHES_APPLIED = True


class LensAsyncWorker:
    """Dedicated background asyncio event loop holding a warm LensAPI instance."""

    def __init__(self):
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self._run_loop, daemon=True, name="FlxLensWorker")
        self.thread.start()
        self._lens = None
        self._lock = threading.Lock()

    def _run_loop(self):
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def get_lens(self):
        _apply_clean_renderer_patches()
        from chrome_lens_py import LensAPI

        with self._lock:
            if self._lens is None:
                windir = os.environ.get("WINDIR", r"C:\Windows")
                tahoma = os.path.join(windir, "Fonts", "tahoma.ttf")
                font_p = tahoma if os.path.exists(tahoma) else None
                self._lens = LensAPI(font_path=font_p)
            return self._lens

    def reset_lens(self):
        with self._lock:
            if self._lens is not None:
                try:
                    asyncio.run_coroutine_threadsafe(self._lens.aclose(), self.loop).result(timeout=2.0)
                except Exception:
                    pass
                self._lens = None

    def run(self, coro):
        future = asyncio.run_coroutine_threadsafe(coro, self.loop)
        return future.result()

    def shutdown(self):
        self.reset_lens()
        try:
            self.loop.call_soon_threadsafe(self.loop.stop)
        except Exception:
            pass


def _composite_region_onto_full(
    region_path: str,
    full_image: Image.Image | None,
    crop_box: tuple[int, int, int, int] | None,
) -> tuple[str, str]:
    """
    Pastes translated region onto full_image if crop_box is provided.
    Returns (display_overlay_path, region_only_path).
    """
    if full_image is None or crop_box is None or not os.path.exists(region_path):
        return region_path, region_path

    try:
        region_overlay = Image.open(region_path).convert("RGBA")
        rx, ry, rw, rh = crop_box
        if region_overlay.size != (rw, rh):
            region_overlay = region_overlay.resize((rw, rh), Image.Resampling.LANCZOS)

        composite = full_image.convert("RGBA").copy()
        composite.paste(region_overlay, (rx, ry))

        comp_path = os.path.join(
            TEMP_WORK_DIR, f"overlay_composite_{os.getpid()}_{int(time.time() * 1000)}.png"
        )
        composite.save(comp_path, format="PNG")
        return comp_path, region_path
    except Exception:
        return region_path, region_path


class TranslatorService:
    """واجهة الترجمة البصرية فوق الصورة عبر عدسة Google Lens."""

    def __init__(self, target_lang: str = "ar"):
        self.target_lang = target_lang
        os.makedirs(TEMP_WORK_DIR, exist_ok=True)
        self._worker: LensAsyncWorker | None = None

    def _ensure_worker(self) -> LensAsyncWorker:
        if self._worker is None:
            self._worker = LensAsyncWorker()
        return self._worker

    def translate_image(
        self,
        image: Image.Image,
        full_image: Image.Image | None = None,
        crop_box: tuple[int, int, int, int] | None = None,
        target_lang: str | None = None,
        source_lang: str | None = None,
    ) -> dict[str, Any]:
        """نقطة الدخول الرئيسية للترجمة فوق الصورة عبر Google Lens."""
        tgt = target_lang or self.target_lang

        t0 = time.perf_counter()
        stamp = f"{os.getpid()}_{int(time.time() * 1000)}"
        input_path = os.path.join(TEMP_WORK_DIR, f"lens_in_{stamp}.png")
        overlay_path = os.path.join(TEMP_WORK_DIR, f"lens_out_{stamp}.png")
        image.save(input_path, format="PNG")

        src_arg = None if (not source_lang or source_lang == "auto") else source_lang

        worker = self._ensure_worker()

        async def _execute_lens(use_new_session: bool = False):
            lens = worker.get_lens()
            return await lens.process_image(
                image_path=input_path,
                target_translation_language=tgt,
                source_translation_language=src_arg,
                output_overlay_path=overlay_path,
                output_format="detailed",
                outline_scale=0.0,
                text_align="auto",
                min_readable_px=8.0,
                erase_mode="patch",
                new_session=use_new_session,
            )

        last_err = None
        res = None
        for attempt in range(2):
            try:
                res = worker.run(_execute_lens(use_new_session=(attempt > 0)))
                break
            except Exception as exc:
                last_err = exc
                if attempt == 0:
                    worker.reset_lens()

        try:
            if os.path.exists(input_path):
                os.remove(input_path)
        except OSError:
            pass

        if res is not None:
            ocr_raw = res.get("ocr_text", "")
            if not ocr_raw and res.get("detailed_blocks"):
                ocr_raw = [b.get("text", "") for b in res["detailed_blocks"] if b.get("text")]
            ocr_text = (
                "\n".join(str(x) for x in ocr_raw).strip()
                if isinstance(ocr_raw, list)
                else str(ocr_raw).strip()
            )

            trans_raw = res.get("translated_text", "")
            translated_text = (
                "\n".join(str(x) for x in trans_raw).strip()
                if isinstance(trans_raw, list)
                else str(trans_raw).strip()
            )

            detected_lang = res.get("detected_language") or "auto"
            comp_path = None
            region_path = None
            if os.path.exists(overlay_path):
                comp_path, region_path = _composite_region_onto_full(overlay_path, full_image, crop_box)

            return {
                "success": True,
                "ocr_text": ocr_text,
                "translated_text": translated_text if translated_text else ocr_text,
                "detected_language": detected_lang,
                "target_language": tgt,
                "overlay_path": comp_path,
                "region_overlay_path": region_path,
                "elapsed_ms": int((time.perf_counter() - t0) * 1000),
            }

        return {
            "success": False,
            "error": str(last_err) if last_err else "تعذرت الترجمة عبر عدسة Google.",
            "ocr_text": "",
            "translated_text": "",
            "overlay_path": None,
            "region_overlay_path": None,
            "elapsed_ms": int((time.perf_counter() - t0) * 1000),
        }

    def close(self) -> None:
        if self._worker is not None:
            self._worker.shutdown()
            self._worker = None
