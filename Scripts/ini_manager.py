"""
ini_manager.py — قراءة وكتابة Flx_Settings.ini بنفس تنسيق AutoHotkey تمامًا.

- الترميز: UTF-16 LE مع BOM (نفس ما يكتبه AHK v1).
- الحفاظ على ترتيب الأقسام والمفاتيح والأقسام غير المعروفة (round-trip آمن).
- التعامل مع تحويل ";" <-> "VKBA" في أسماء المفاتيح.
- الفصل على أول "=" فقط (لأن القيم قد تحتوي فواصل مثل: Send, ^+{Left}{Del}).
"""

import contextlib
import os
import re
import shutil
import time

INI_ENCODING = "utf-16"

SECTION_RE = re.compile(r"^\[(.+)\]$")

# عدد النسخ الاحتياطية التي تُحتفظ بها قبل الحذف التلقائي للأقدم
MAX_BACKUPS = 10


def backup_file(path):
    """نسخة احتياطية مؤرخة قبل أي تعديل — تُحفظ في مجلد Backups بجوار الملف."""
    try:
        if not os.path.exists(path):
            return None
        backup_dir = os.path.join(os.path.dirname(path), "Backups")
        os.makedirs(backup_dir, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        stem = os.path.splitext(os.path.basename(path))[0]
        ext = os.path.splitext(path)[1]
        target = os.path.join(backup_dir, f"{stem}_{stamp}{ext}")
        shutil.copy2(path, target)
        # حذف الأقدم إذا تجاوزنا الحد
        pattern = re.compile(rf"^{re.escape(stem)}_\d{{8}}_\d{{6}}{re.escape(ext)}$")
        backups = sorted(f for f in os.listdir(backup_dir) if pattern.match(f))
        for old in backups[:-MAX_BACKUPS]:
            with contextlib.suppress(OSError):
                os.remove(os.path.join(backup_dir, old))
        return target
    except OSError:
        return None


class IniDocument:
    """مستند INI مرتّب يحافظ على الأقسام والمفاتيح كما هي."""

    def __init__(self):
        self._sections = {}  # dict محفوظ الترتيب: section -> OrderedDict(key -> value)
        self._load_failed = False  # True إذا تعذّرت قراءة الملف الأصلي (نمنع الكتابة فوقه)

    # ---------- تحميل وحفظ ----------

    @classmethod
    def load(cls, path):
        doc = cls()
        # أول تشغيل على جهاز جديد: الملف غير موجود بعد — نبدأ بمستند فارغ
        # (نفس سلوك IniRead في AHK الذي يرجع القيمة الافتراضية)، ويُنشأ عند أول حفظ
        if not os.path.exists(path):
            return doc
        try:
            with open(path, "rb") as f:
                data = f.read()
        except OSError:
            # ملف مقفل أو غير قابل للقراءة — نمنع الكتابة فوقه لاحقًا
            doc._load_failed = True
            return doc

        raw = cls._decode(data)
        if raw is None:
            # لم يُفكّ بأي ترميز معروف — نمنع الكتابة فوقه بدل اعتباره فارغًا
            doc._load_failed = True
            return doc
        current = ""
        for line in raw.splitlines():
            line = line.strip()
            if not line:
                continue
            m = SECTION_RE.match(line)
            if m:
                current = m.group(1).strip()
                if current not in doc._sections:
                    doc._sections[current] = {}
                continue
            if "=" in line and current:
                key, value = line.split("=", 1)
                doc._sections[current][key.strip()] = value.strip()
            elif current:
                # سطر بدون قيمة (مفتاح فارغ القيمة) — نحافظ عليه
                doc._sections[current].setdefault(line, "")
        return doc

    @staticmethod
    def _decode(data):
        """يفك ترميز ملف INI مع دعم الترميزات القديمة (ANSI...) بدل اعتبار الملف فارغًا."""
        if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
            candidates = ("utf-16",)
        elif data[:3] == b"\xef\xbb\xbf":
            candidates = ("utf-8-sig",)
        else:
            candidates = ("utf-8", "cp1256", "cp1252", "latin-1")
        for enc in candidates:
            try:
                return data.decode(enc)
            except (UnicodeError, LookupError):
                continue
        return None

    def save(self, path):
        # حماية: إن تعذّرت قراءة الملف الأصلي فلا نكتب فوقه أبدًا (تفادي فقدان الإعدادات)
        if getattr(self, "_load_failed", False):
            raise OSError(
                "تعذّر قراءة ملف الإعدادات الأصلي — أُلغي الحفظ لحماية بياناتك."
            )
        lines = []
        for section, keys in self._sections.items():
            lines.append(f"[{section}]")
            for key, value in keys.items():
                if value:
                    lines.append(f"{key}={value}")
                else:
                    lines.append(f"{key}=")
            lines.append("")
        tmp = path + ".tmp"
        try:
            with open(tmp, "w", encoding=INI_ENCODING) as f:
                f.write("\n".join(lines))
            os.replace(tmp, path)
        except OSError:
            with contextlib.suppress(OSError):
                os.remove(tmp)
            raise

    # ---------- وصول عام ----------

    def sections(self):
        return list(self._sections.keys())

    def get_section(self, name, create=False):
        if name not in self._sections:
            if not create:
                return {}
            self._sections[name] = {}
        return self._sections[name]

    def get_value(self, section, key, default=""):
        sec = self.get_section(section)
        if key in sec:
            return sec[key]
        # AHK غير حساس لحالة الحروف في أسماء المفاتيح
        for k, v in sec.items():
            if k.lower() == key.lower():
                return v
        return default

    def set_value(self, section, key, value):
        sec = self.get_section(section, create=True)
        # حذف أي صيغة بنفس الاسم بحالة مختلفة حتى لا تتكرر المفاتيح
        for k in list(sec.keys()):
            if k.lower() == key.lower():
                del sec[k]
        sec[key] = value

    def delete_value(self, section, key):
        sec = self.get_section(section)
        for k in list(sec.keys()):
            if k.lower() == key.lower():
                del sec[k]
                return True
        return False


# ================= أدوات خاصة بمجال FlxAHK =================


def normalize_stored_key(key):
    """توحيد اسم المفتاح قبل تخزينه في INI (كما يفعل محمل Flx.ahk)."""
    key = key.strip().strip('"')
    key = key.replace(";", "VKBA").replace("=", "VKBB")
    return key


def display_key(key):
    """عرض المفتاح للمستخدم: VKBA تصبح ; و VKBB تصبح ="""
    return key.replace("VKBA", ";").replace("VKBB", "=")


def split_fullkey(fullkey):
    """'k|ahk_exe explorer.exe' -> ('k', 'ahk_exe explorer.exe')"""
    fullkey = fullkey.strip()
    if "|" in fullkey:
        key, cond = fullkey.split("|", 1)
        return key.strip(), cond.strip()
    return fullkey, ""


def join_fullkey(key, condition):
    key = normalize_stored_key(key)
    condition = condition.strip()
    if condition:
        return f"{key}|{condition}"
    return key


def strip_modifiers(key):
    """إزالة رموز المعدلات +^!# من اسم المفتاح (نفس RegExReplace في AHK)."""
    return re.sub(r"[+^!#]", "", key)


SCRIPT_OPTIONS_SECTION = "ScriptOptions"


def parse_script_options(raw):
    """يفك قيمة [ScriptOptions] إلى {'admin': bool, 'dir': str}."""
    opts = {"admin": False, "dir": ""}
    if not raw:
        return opts
    for part in raw.split("|"):
        part = part.strip()
        if part == "admin=1":
            opts["admin"] = True
        elif part.startswith("dir="):
            opts["dir"] = part[4:].strip()
    return opts


def build_script_options(admin=False, workdir=""):
    """يبني قيمة [ScriptOptions] من الأعلام (نفس الصيغة التي يقرأها Flx.ahk)."""
    parts = []
    if admin:
        parts.append("admin=1")
    if workdir and workdir.strip():
        parts.append("dir=" + workdir.strip())
    return "|".join(parts)


HOTKEY_TYPES = {
    "simple": ("CustomHotkeys", "بسيط (Flx)"),
    "advanced": ("AdvancedScripts", "متقدم (Flx)"),
    "noflx": ("NoFlx", "بسيط (NoFlx)"),
}

SECTION_TO_KIND = {sec: kind for kind, (sec, _label) in HOTKEY_TYPES.items()}


def namespace_kinds(kind):
    """إرجاع أنواع الاختصارات التي تشترك في نفس نطاق التفعيل (Flx مقابل بدون Flx)."""
    if kind == "noflx":
        return ("noflx",)
    if kind in ("simple", "advanced"):
        return ("simple", "advanced")
    return tuple(HOTKEY_TYPES.keys())


def same_namespace(kind_a, kind_b):
    """هل يتشارك نوعا الاختصار نفس نطاق التشغيل؟"""
    return (kind_a == "noflx") == (kind_b == "noflx")


def split_ahk_action(raw_action):
    """يفصل مسار ملف .ahk عن معاملات التشغيل الاختيارية بعده."""
    text = (raw_action or "").strip()
    if not text or re.match(r"^(?:run|send(?:input|play|event)?)(?=[\s,])", text, re.IGNORECASE):
        return None, ""
    if text.startswith('"'):
        end_quote = text.find('"', 1)
        if end_quote != -1:
            candidate = text[1:end_quote].strip()
            if candidate.lower().endswith(".ahk"):
                return candidate.replace("/", "\\"), text[end_quote + 1 :].strip()
    match = re.match(r"^(.+?\.ahk)(?=\s|$)(.*)$", text, re.IGNORECASE)
    if match:
        return (
            match.group(1).strip().strip('"').replace("/", "\\"),
            match.group(2).strip(),
        )
    return None, ""


def _extract_ahk_script_target(raw_action):
    """يستخرج مسار ملف .ahk فقط مع تجاهل أي معاملات تمرير بعده."""
    target, _args = split_ahk_action(raw_action)
    return target


class HotkeyEntry:
    """صف اختصار واحد موحّد من أي قسم."""

    def __init__(self, kind, fullkey, action):
        self.kind = kind  # simple | advanced | noflx
        self.fullkey = fullkey  # كما هو مخزن في INI
        self.action = action  # القيمة المخزنة
        self.key, self.condition = split_fullkey(fullkey)

    @property
    def type_label(self):
        return HOTKEY_TYPES[self.kind][1]

    @property
    def is_script_action(self):
        if self.kind == "advanced":
            return True
        return _extract_ahk_script_target(self.action) is not None

    def resolved_script_path(self, base_dir):
        if not self.is_script_action:
            return None
        action = _extract_ahk_script_target(self.action) or self.action.strip().replace("/", "\\")
        if action.startswith("\\") or (len(action) > 1 and action[1] == ":"):
            return action
        direct = os.path.join(base_dir, action)
        if os.path.exists(direct) or "\\" in action:
            return direct
        in_scripts = os.path.join(base_dir, "Scripts", action)
        if os.path.exists(in_scripts):
            return in_scripts
        return in_scripts if self.kind == "noflx" else direct


class FlxConfig:
    """واجهة عالية المستوى فوق IniDocument لمشروع FlxAHK."""

    SETTINGS_KEYS = (
        "MonitoredFolders",
        "MonitoredFoldersWithSub",
        "ExcludedFolders",
        "ProcessNames",
        "CheckInterval",
        "IsSecureMode",
        "ShowActivityNotifications",
    )

    def __init__(self, ini_path):
        self.ini_path = ini_path
        self.doc = IniDocument.load(ini_path)

    # ---------- حفظ ----------

    def save(self):
        backup_file(self.ini_path)
        self.doc.save(self.ini_path)

    # ---------- إعدادات عامة ----------

    def get_base_hotkey(self):
        return self.doc.get_value("HotkeySettings", "BaseKey", "SC056")

    def set_base_hotkey(self, value):
        self.doc.set_value("HotkeySettings", "BaseKey", value.strip())

    def get_settings(self):
        defaults = {
            "MonitoredFolders": "",
            "MonitoredFoldersWithSub": "",
            "ExcludedFolders": "",
            "ProcessNames": "telegram.exe",
            "CheckInterval": "1000",
            "IsSecureMode": "0",
            "ShowActivityNotifications": "0",
        }
        out = {}
        for key, default in defaults.items():
            out[key] = self.doc.get_value("Settings", key, default)
        return out

    def update_settings(self, values):
        for key in self.SETTINGS_KEYS:
            if key in values:
                self.doc.set_value("Settings", key, str(values[key]).strip())

    # ---------- الاختصارات ----------

    def iter_hotkeys(self):
        for kind, (section, _label) in HOTKEY_TYPES.items():
            for fullkey, value in self.doc.get_section(section).items():
                yield HotkeyEntry(kind, fullkey, value)

    def find_conflict(self, fullkey, exclude_kind=None, exclude_fullkey=None, target_kind=None):
        """البحث عن نفس الاختصار داخل نفس النطاق (Flx مقابل NoFlx) دون حساسية لحالة الحروف."""
        wanted = fullkey.lower()
        allowed_kinds = set(namespace_kinds(target_kind)) if target_kind else None
        for entry in self.iter_hotkeys():
            if allowed_kinds is not None and entry.kind not in allowed_kinds:
                continue
            if (
                exclude_fullkey
                and (exclude_kind is None or same_namespace(exclude_kind, entry.kind))
                and entry.fullkey.lower() == exclude_fullkey.lower()
            ):
                continue
            if entry.fullkey.lower() == wanted:
                return entry
        return None

    def has_script_for_fullkey(self, fullkey):
        """التحقق هل ما زال هناك اختصار سكربت مرتبط بنفس المفتاح في أي نطاق."""
        wanted = fullkey.lower()
        return any(
            entry.fullkey.lower() == wanted and entry.is_script_action
            for entry in self.iter_hotkeys()
        )

    def upsert_hotkey(self, kind, fullkey, action):
        section = HOTKEY_TYPES[kind][0]
        # استبدال أي نسخة سابقة ضمن نفس النطاق فقط (Flx لا يحذف NoFlx والعكس)
        for k in namespace_kinds(kind):
            self.doc.delete_value(HOTKEY_TYPES[k][0], fullkey)
        self.doc.set_value(section, fullkey, action)

    def remove_hotkey(self, kind, fullkey):
        """حذف الاختصار من نطاقه فقط دون المساس باختصار نفس المفتاح في النطاق الآخر."""
        removed = False
        for k in namespace_kinds(kind):
            if self.doc.delete_value(HOTKEY_TYPES[k][0], fullkey):
                removed = True
        if not self.has_script_for_fullkey(fullkey):
            self.doc.delete_value(SCRIPT_OPTIONS_SECTION, fullkey)
        return removed

    def remove_hotkey_everywhere(self, fullkey):
        removed = False
        for _kind, (section, _label) in HOTKEY_TYPES.items():
            if self.doc.delete_value(section, fullkey):
                removed = True
        # حذف خيارات السكربت المرتبطة بالمفتاح المحذوف
        self.doc.delete_value(SCRIPT_OPTIONS_SECTION, fullkey)
        return removed

    # ---------- خيارات السكربت (تشغيل كمسؤول / مجلد العمل) ----------

    def get_script_options(self, fullkey):
        return parse_script_options(
            self.doc.get_value(SCRIPT_OPTIONS_SECTION, fullkey, "")
        )

    def set_script_options(self, fullkey, admin=False, workdir=""):
        raw = build_script_options(admin, workdir)
        if raw:
            self.doc.set_value(SCRIPT_OPTIONS_SECTION, fullkey, raw)
        else:
            self.doc.delete_value(SCRIPT_OPTIONS_SECTION, fullkey)

    # ---------- السكربتات ----------

    def used_scripts(self):
        used = set()
        for sec in ("AdvancedScripts", "NoFlx", "CustomHotkeys"):
            for value in self.doc.get_section(sec).values():
                target = _extract_ahk_script_target(value)
                if not target and sec == "AdvancedScripts":
                    target = value.strip().replace("/", "\\")
                if not target:
                    continue
                if "\\" not in target and ":" not in target:
                    target = "Scripts\\" + target
                used.add(target)
        return used

    # ---------- حزم المشاركة ----------

    PACK_SECTIONS = ("HotkeySettings", "CustomHotkeys", "AdvancedScripts", "NoFlx")

    def export_pack(self, path):
        """تصدير الاختصارات (بدون الإعدادات العامة الشخصية) إلى ملف حزمة."""
        doc = IniDocument()
        for sec in self.PACK_SECTIONS:
            for k, v in self.doc.get_section(sec).items():
                doc.set_value(sec, k, v)
        doc.save(path)
        return path

    def import_pack(self, path):
        """استيراد حزمة اختصارات — المفاتيح المتطابقة تُستبدل، والباقي يُضاف."""
        src = IniDocument.load(path)
        count = 0
        for sec in self.PACK_SECTIONS[1:]:
            kind = SECTION_TO_KIND.get(sec)
            for k, v in src.get_section(sec).items():
                if kind:
                    self.remove_hotkey(kind, k)
                else:
                    self.remove_hotkey_everywhere(k)
                self.doc.set_value(sec, k, v)
                count += 1
        if count:
            self.save()
        return count
