"""
silent_ocr.py - Production-Grade Silent OCR & Screen Translation Engine for FlxAHK
Features:
- Dual language support: Arabic (ara) & English (eng) with Tesseract OCR.
- Windows Native OCR (Windows.Media.Ocr) automatic fallback engine.
- Dimension-aware adaptive multi-pass OCR (single-line PSM 7 vs multi-line PSM 6/3/11).
- Advanced multi-stage preprocessing: smart upscaling, dark-mode inversion,
  autocontrast, Otsu binarization, and border padding.
- Advanced text post-processing: line deduplication, noise stripping, artifact cleanup.
- Smart Bidirectional Translation (Arabic <-> English) with multi-endpoint fallback.
- Native Win32 Unicode clipboard integration with retry resilience.
- Zero console window flashing (designed for pythonw.exe).
"""
import sys
import os
import re
import json
import time
import unicodedata
import urllib.request
import urllib.parse
import subprocess
import ctypes
from PIL import Image, ImageOps, ImageEnhance, ImageStat
import pytesseract

import shutil

# ==============================================================================
# 1. Resolve Tesseract and Tessdata Paths
# ==============================================================================
_local_app = os.environ.get("LOCALAPPDATA", "")
_prog_files = os.environ.get("ProgramFiles", r"C:\Program Files")
_prog_x86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")

TESSERACT_CANDIDATES = [
    os.path.join(_prog_files, "Tesseract-OCR", "tesseract.exe"),
    os.path.join(_prog_x86, "Tesseract-OCR", "tesseract.exe"),
]
if _local_app:
    TESSERACT_CANDIDATES.append(os.path.join(_local_app, "Programs", "Tesseract-OCR", "tesseract.exe"))

TESSDATA_CANDIDATES = []
if _local_app:
    TESSDATA_CANDIDATES.extend([
        os.path.join(_local_app, "Programs", "Tesseract", "tessdata"),
        os.path.join(_local_app, "Programs", "Tesseract-OCR", "tessdata"),
    ])
TESSDATA_CANDIDATES.extend([
    os.path.join(_prog_files, "Tesseract-OCR", "tessdata"),
    os.path.join(_prog_x86, "Tesseract-OCR", "tessdata"),
])

tesseract_exe = shutil.which("tesseract")
if not tesseract_exe:
    for cand in TESSERACT_CANDIDATES:
        if os.path.isfile(cand):
            tesseract_exe = cand
            break
if not tesseract_exe:
    tesseract_exe = os.path.join(_prog_files, "Tesseract-OCR", "tesseract.exe")

tessdata_dir = None
for cand in TESSDATA_CANDIDATES:
    if os.path.isdir(cand) and os.path.isfile(os.path.join(cand, "ara.traineddata")):
        tessdata_dir = cand
        break
if not tessdata_dir:
    for cand in TESSDATA_CANDIDATES:
        if os.path.isdir(cand):
            tessdata_dir = cand
            break

if tessdata_dir:
    os.environ["TESSDATA_PREFIX"] = tessdata_dir

pytesseract.pytesseract.tesseract_cmd = tesseract_exe


# ==============================================================================
# 2. Resilient Win32 Direct Clipboard Setter
# ==============================================================================
def set_clipboard(text: str) -> bool:
    """Sets Unicode text directly to Windows Clipboard using CF_UNICODETEXT with retries."""
    if not text:
        return False
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.restype = ctypes.c_int

    user32.OpenClipboard.argtypes = [ctypes.c_void_p]
    user32.OpenClipboard.restype = ctypes.c_int
    user32.EmptyClipboard.argtypes = []
    user32.EmptyClipboard.restype = ctypes.c_int
    user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    user32.SetClipboardData.restype = ctypes.c_void_p
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = ctypes.c_int

    GMEM_MOVEABLE = 0x0002
    CF_UNICODETEXT = 13

    # Try opening clipboard up to 5 times (in case another app briefly locks it)
    opened = False
    for _ in range(5):
        if user32.OpenClipboard(None):
            opened = True
            break
        time.sleep(0.04)

    if not opened:
        return False

    try:
        user32.EmptyClipboard()
        data = text.encode("utf-16le") + b"\x00\x00"
        h_mem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
        if h_mem:
            p_mem = kernel32.GlobalLock(h_mem)
            if p_mem:
                ctypes.memmove(p_mem, data, len(data))
                kernel32.GlobalUnlock(h_mem)
                user32.SetClipboardData(CF_UNICODETEXT, h_mem)
        return True
    except Exception:
        return False
    finally:
        user32.CloseClipboard()


# ==============================================================================
# 3. Image Preprocessing & Multi-Pass Strategy
# ==============================================================================
def otsu_threshold(im_gray: Image.Image) -> int:
    """Calculates Otsu threshold for binarization."""
    hist = im_gray.histogram()
    total = sum(hist)
    if total == 0:
        return 128
    current_max, threshold = 0.0, 128
    sum_total = sum(i * hist[i] for i in range(256))
    sum_b, weight_b = 0.0, 0.0
    for i in range(256):
        weight_b += hist[i]
        if weight_b == 0:
            continue
        weight_f = total - weight_b
        if weight_f == 0:
            break
        sum_b += i * hist[i]
        m_b = sum_b / weight_b
        m_f = (sum_total - sum_b) / weight_f
        var_between = weight_b * weight_f * (m_b - m_f) ** 2
        if var_between > current_max:
            current_max = var_between
            threshold = i
    return threshold


def preprocess_image(
    img: Image.Image,
    invert_mode: str = "auto",
    binarize: bool = False,
    is_single_line: bool = False,
) -> Image.Image:
    """
    Transforms screen snip into high-contrast image optimal for Tesseract:
    - Removes subpixel color fringing via grayscale.
    - Inverts dark-mode backgrounds (light text on dark background -> dark on white).
    - Dimension-aware smart upscaling for small font sizes.
    - Autocontrast stretching & contrast enhancement.
    - 25px white border padding to protect edge characters.
    """
    gray = img.convert("L")
    stat = ImageStat.Stat(gray)
    mean_val = stat.mean[0]

    # Invert decision: light text on dark background
    if invert_mode == "force":
        gray = ImageOps.invert(gray)
    elif invert_mode == "auto":
        w, h = gray.size
        if w > 10 and h > 10:
            top_stat = ImageStat.Stat(gray.crop((0, 0, w, 2))).mean[0]
            bottom_stat = ImageStat.Stat(gray.crop((0, h - 2, w, h))).mean[0]
            border_mean = (top_stat + bottom_stat) / 2
            is_dark = border_mean < 130 or mean_val < 125
        else:
            is_dark = mean_val < 125

        if is_dark:
            gray = ImageOps.invert(gray)

    # Autocontrast stretching
    gray = ImageOps.autocontrast(gray, cutoff=1)

    # Dimension-aware smart upscaling
    w, h = gray.size
    scale = 1
    if h < 45 or w < 140:
        scale = 3
    elif h < 85 or w < 240 or (is_single_line and h < 110):
        scale = 2

    if scale > 1:
        gray = gray.resize((w * scale, h * scale), Image.Resampling.LANCZOS)

    if binarize:
        t = otsu_threshold(gray)
        gray = gray.point(lambda p: 255 if p > t else 0)
    else:
        enhancer = ImageEnhance.Contrast(gray)
        gray = enhancer.enhance(1.35)

    # 25px border padding
    gray = ImageOps.expand(gray, border=25, fill=255)
    return gray


# ==============================================================================
# 4. Text Post-Processing & Deduplication
# ==============================================================================
def clean_text(text: str) -> str:
    """Cleans up OCR artifacts, deduplicates line fragments, preserves paragraphs, and strips noise."""
    if not text:
        return ""
    text = unicodedata.normalize("NFC", text)
    # Strip replacement char, zero-width spaces, LRM, RLM, BOM
    text = re.sub(r"[\ufffd\u200B-\u200F\uFEFF]", "", text)
    # Strip non-printable control characters except \t and \n
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", "", text)

    lines = [line.strip() for line in text.splitlines()]
    cleaned = []
    prev_line = ""

    for line in lines:
        # Strip leading/trailing border noise characters
        line = re.sub(r"^[\s\.,~_`\^\|\'\":\-=+<>•\ufffd]+", "", line)
        line = re.sub(r"[\s\.,~_`\^\|\'\":\-=+<>•\ufffd]+$", "", line)
        line = line.strip()

        # Filter out stray single-character OCR noise lines
        if len(line) <= 1 and not line.isalnum():
            continue

        if not line:
            if cleaned and cleaned[-1] != "":
                cleaned.append("")
            continue

        # Line deduplication: detect Tesseract line-segmentation glitches where adjacent lines overlap
        if prev_line:
            words_prev = set(prev_line.split())
            words_curr = set(line.split())
            overlap = words_prev.intersection(words_curr)
            min_len = min(len(words_prev), len(words_curr))
            # If high overlap or one line is a strict substring of the other
            if (line in prev_line or prev_line in line) or (min_len >= 2 and len(overlap) / min_len >= 0.6):
                # Keep the longer line
                if len(line) > len(prev_line):
                    cleaned[-1] = line
                    prev_line = line
                continue

        cleaned.append(line)
        prev_line = line

    result = "\n".join(cleaned).strip()
    # Check if result contains enough meaningful alphanumeric or Arabic characters
    meaningful = sum(1 for c in result if c.isalnum() or ("\u0600" <= c <= "\u06ff"))
    return result if meaningful >= 2 else ""


# ==============================================================================
# 5. Windows Native OCR Fallback Engine
# ==============================================================================
def perform_windows_native_ocr(img_path: str) -> str:
    """Invokes Windows Native OCR (Windows.Media.Ocr) via PowerShell if Tesseract fails."""
    ps_script = rf"""
$null = [System.Reflection.Assembly]::LoadWithPartialName("System.Runtime.WindowsRuntime")
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType = WindowsRuntime]
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]

$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {{ $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 }} | Select-Object -First 1

function AwaitWinRT($op, $type) {{
    $t = $asTask.MakeGenericMethod($type).Invoke($null, @($op))
    $t.Wait(3500) | Out-Null
    return $t.Result
}}

try {{
    $f = AwaitWinRT ([Windows.Storage.StorageFile]::GetFileFromPathAsync('{img_path}')) ([Windows.Storage.StorageFile])
    $s = AwaitWinRT ($f.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
    $d = AwaitWinRT ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($s)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $b = AwaitWinRT ($d.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])

    $langAr = New-Object Windows.Globalization.Language("ar-SA")
    $eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($langAr)
    if ($null -eq $eng) {{
        $eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
    }}

    $res = AwaitWinRT ($eng.RecognizeAsync($b)) ([Windows.Media.Ocr.OcrResult])
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
    [Console]::Out.Write($res.Text)
}} catch {{
    exit 1
}}
"""
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=8,
        )
        if proc.returncode == 0 and proc.stdout:
            return clean_text(proc.stdout)
    except Exception:
        pass
    return ""


# ==============================================================================
# 6. Multi-Pass OCR Execution
# ==============================================================================
def perform_ocr(img_path: str) -> str:
    """Executes geometry-adaptive multi-pass OCR with automatic Windows OCR fallback."""
    original_img = Image.open(img_path)
    gray = original_img.convert("L")
    stat = ImageStat.Stat(gray)

    # Quick blank check: if image is uniform solid color (stddev < 3.5), no text exists
    if stat.stddev[0] < 3.5:
        return ""

    w, h = original_img.size
    is_single_line = (h < 85) or ((w / max(h, 1)) >= 2.5)

    # Determine PSM sequence based on geometry
    if is_single_line:
        psm_passes = [7, 6, 11]
    else:
        psm_passes = [6, 3, 11]

    # Pass Series 1: Enhanced Grayscale
    p1 = preprocess_image(original_img, invert_mode="auto", binarize=False, is_single_line=is_single_line)
    for psm in psm_passes:
        try:
            t = pytesseract.image_to_string(p1, lang="ara+eng", config=f"--psm {psm}")
            res = clean_text(t)
            if len(res) >= 2:
                return res
        except Exception:
            pass

    # Pass Series 2: Otsu Binarization
    p_otsu = preprocess_image(original_img, invert_mode="auto", binarize=True, is_single_line=is_single_line)
    primary_psm = 7 if is_single_line else 6
    try:
        t = pytesseract.image_to_string(p_otsu, lang="ara+eng", config=f"--psm {primary_psm}")
        res = clean_text(t)
        if len(res) >= 2:
            return res
    except Exception:
        pass

    # Pass Series 3: Inverted Polarity (if dark/light detection was borderline)
    opposite_mode = "none" if stat.mean[0] < 128 else "force"
    p_inv = preprocess_image(original_img, invert_mode=opposite_mode, binarize=False, is_single_line=is_single_line)
    try:
        t = pytesseract.image_to_string(p_inv, lang="ara+eng", config=f"--psm {primary_psm}")
        res = clean_text(t)
        if len(res) >= 2:
            return res
    except Exception:
        pass

    # Pass Series 4: Windows Native OCR Fallback
    try:
        win_res = perform_windows_native_ocr(img_path)
        if len(win_res) >= 2:
            return win_res
    except Exception:
        pass

    return ""


# ==============================================================================
# 7. Bidirectional Translation
# ==============================================================================
def has_arabic(text: str) -> bool:
    """Returns True if text contains Arabic characters."""
    return any(
        "\u0600" <= c <= "\u06ff"
        or "\u0750" <= c <= "\u077f"
        or "\u08a0" <= c <= "\u08ff"
        for c in text
    )


def translate_text(text: str) -> str:
    """
    Translates text smartly:
    - Arabic -> English
    - English / other languages -> Arabic
    - Uses Google Translate gtx with clients5 fallback.
    - Preserves sentence breaks and paragraphs.
    """
    if not text:
        return ""

    target_lang = "ar"  # ALWAYS translate to Arabic (tl=ar, sl=auto) as requested
    encoded = urllib.parse.quote(text)

    # Endpoint 1: Google Translate gtx (primary)
    url1 = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl={target_lang}&dt=t&q={encoded}"
    try:
        req = urllib.request.Request(
            url1,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
        )
        with urllib.request.urlopen(req, timeout=5) as response:
            data = json.loads(response.read().decode("utf-8"))
            parts = [part[0] for part in data[0] if part and part[0]]
            res = "".join(parts).strip()
            if res:
                return res
    except Exception:
        pass

    # Endpoint 2: Google clients5 fallback
    url2 = f"https://clients5.google.com/translate_a/t?client=dict-chrome-ex&sl=auto&tl={target_lang}&q={encoded}"
    try:
        req = urllib.request.Request(
            url2,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
        )
        with urllib.request.urlopen(req, timeout=5) as response:
            resp_bytes = response.read()
            resp_str = resp_bytes.decode("utf-8")
            try:
                data = json.loads(resp_str)
                if isinstance(data, list) and len(data) > 0 and isinstance(data[0], str):
                    res = data[0].strip()
                    if res:
                        return res
            except Exception:
                match = re.search(r'\["((?:[^"\\]|\\.)*)"', resp_str)
                if match:
                    raw_json = f'"{match.group(1)}"'
                    return json.loads(raw_json).strip()
    except Exception:
        pass

    return ""  # Fail explicitly so caller does not report untranslated text as translated


# ==============================================================================
# 8. Main CLI Entry Point
# ==============================================================================
def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    if len(sys.argv) < 2:
        sys.exit(1)

    img_path = sys.argv[1]
    do_translate = "--translate" in sys.argv
    out_file = None

    if "--out" in sys.argv:
        idx = sys.argv.index("--out")
        if idx + 1 < len(sys.argv):
            out_file = sys.argv[idx + 1]

    # If translating a text file directly (selected text without OCR)
    if "--text-file" in sys.argv:
        idx = sys.argv.index("--text-file")
        if idx + 1 < len(sys.argv):
            in_file = sys.argv[idx + 1]
            try:
                with open(in_file, "r", encoding="utf-8-sig", errors="ignore") as f:
                    extracted = f.read().strip()
            except Exception:
                extracted = ""

            if extracted and do_translate:
                try:
                    final_text = translate_text(extracted)
                except Exception:
                    final_text = ""
            else:
                final_text = extracted

            if final_text:
                set_clipboard(final_text)

            if out_file:
                try:
                    with open(out_file, "w", encoding="utf-8") as f:
                        f.write(final_text)
                except Exception:
                    pass

            sys.exit(0 if final_text else 2)

    if not os.path.exists(img_path):
        sys.exit(1)

    # 1. OCR Extraction
    try:
        extracted = perform_ocr(img_path)
    except Exception:
        extracted = ""

    # 2. Translation if requested
    if not extracted:
        final_text = ""
    elif do_translate:
        try:
            final_text = translate_text(extracted)
        except Exception:
            final_text = ""
    else:
        final_text = extracted

    # 3. Direct Windows Clipboard Assignment
    if final_text:
        set_clipboard(final_text)

    # 4. Save to output file
    if out_file:
        try:
            with open(out_file, "w", encoding="utf-8") as f:
                f.write(final_text)
        except Exception:
            pass

    # 5. Write to stdout
    if final_text:
        try:
            sys.stdout.buffer.write(final_text.encode("utf-8"))
        except Exception:
            pass

    sys.exit(0 if final_text else 2)


if __name__ == "__main__":
    main()
