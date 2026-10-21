"""
fix_encoding.py — يضمن أن ملفات AutoHotkey محفوظة بترميز UTF-8 مع BOM.

سبب الحاجة: AutoHotkey v1 لا يقرأ العربية من ملفات UTF-8 بدون BOM، فتظهر
كرموز مشوّهة. أدوات الذكاء الاصطناعي تحفظ الملفات غالبًا بدون BOM.

الاستخدام:
    python fix_encoding.py          # إصلاح كل ملفات .ahk
    python fix_encoding.py --check  # فحص فقط بدون تعديل (كود خروج 1 عند وجود مشاكل)

ملاحظة: لا يلمس Flx_Settings.ini (يبقى UTF-16 كما يتوقعه ini_manager.py)
ولا ملفات .py (تبقى UTF-8 بدون BOM).
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SKIP_DIRS = {".git", "__pycache__", ".ruff_cache", ".qodo", "Backups", "anilist_images"}
TARGET_SUFFIXES = {".ahk"}
BOM = b"\xef\xbb\xbf"


def iter_targets(root):
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in TARGET_SUFFIXES:
            continue
        if any(part in SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        yield path


def decode_bytes(data):
    """يفك الترميز مع دعم الملفات القديمة (ANSI/cp1256) والـ UTF-16."""
    if data.startswith(BOM):
        return data[len(BOM):].decode("utf-8")
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    for encoding in ("cp1256", "cp1252", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return None


def fix_file(path):
    """يرجع (الحالة, الرسالة): الحالة إما ok أو fixed أو error."""
    data = path.read_bytes()
    has_bom = data.startswith(BOM)
    text = decode_bytes(data)
    if text is None:
        return "error", "تعذّر فك ترميز الملف"
    fixed = text.encode("utf-8")
    if has_bom and data == BOM + fixed:
        return "ok", ""
    path.write_bytes(BOM + fixed)
    return "fixed", "أُضيف BOM" if not has_bom else "أُعيد الحفظ بترميز سليم"


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass
    check_only = "--check" in sys.argv
    fixed = ok = errors = 0
    for path in iter_targets(ROOT):
        rel = path.relative_to(ROOT)
        if check_only:
            data = path.read_bytes()
            if not data.startswith(BOM):
                print(f"[ناقص] {rel}")
                fixed += 1
            else:
                ok += 1
            continue
        status, message = fix_file(path)
        if status == "fixed":
            print(f"[إصلاح] {rel} — {message}")
            fixed += 1
        elif status == "ok":
            ok += 1
        else:
            print(f"[خطأ] {rel} — {message}")
            errors += 1

    action = "تحتاج إصلاحاً" if check_only else "تم إصلاحها"
    print(f"\nالنتيجة: {fixed} {action} | {ok} سليمة | {errors} خطأ")
    if check_only and fixed:
        return 1
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
