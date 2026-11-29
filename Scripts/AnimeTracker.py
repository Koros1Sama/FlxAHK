"""
AnimeTracker.py — واجهة متابعة الأنمي والمسلسلات والأفلام (PySide6).

- فحص تلقائي شامل للمجلد الرئيسي D:\\مسلسلات (أنمي، مسلسلات، أفلام، كرتون).
- يدعم البنية المتعددة: مجلدات مباشرة، أو تصنيفات فرعية (Completed, Planing, Watching...).
- استخراج البوستر بأعلى دقة متوفرة (256x256) من desktop.ini / *.ico أو أقرب صورة غلاف.
- ربط ذكي مع سجل VLC (VlcHistory.ini) حتى لو نُقلت الملفات بين التصنيفات.
- فلاتر حديثة للأقسام (أنمي، مسلسلات، أفلام، كرتون) وحالات المشاهدة.
- نافذة مخصصة لعرض واختيار وتشغيل أي حلقة مباشرة.
"""

import os
import re
import sys
import subprocess
import webbrowser

from PySide6.QtCore import Qt, QEvent, QThread, Signal
from PySide6.QtGui import (
    QPixmap,
    QColor,
    QPainter,
    QFont,
    QIcon,
)
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QScrollArea,
    QFrame,
    QProgressBar,
    QComboBox,
    QMessageBox,
    QFileDialog,
    QDialog,
    QListWidget,
    QListWidgetItem,
    QButtonGroup,
    QProgressDialog,
)

import anilist_client as AL

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(SCRIPTS_DIR)
CONFIG_PATH = os.path.join(SCRIPTS_DIR, "AnimeTracker.ini")
VLC_HISTORY = os.path.join(SCRIPTS_DIR, "VlcHistory.ini")

DEFAULT_ROOT = r"D:\مسلسلات"
VIDEO_EXTS = {".mp4", ".mkv", ".avi", ".rmvb", ".flv", ".webm", ".wmv", ".mov"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}

# المجلدات التنظيمية التي لا تُعامل كعمل فني مستقل بل يُفحص ما بداخلها
CATEGORY_FOLDERS = {"anime", "series", "cartoons", "movies", "manga"}
STATUS_FOLDERS = {"completed", "watching", "planing", "broken", "new folder"}

CARD_WIDTH = 245
POSTER_HEIGHT = 220

THEME = """
QMainWindow, QWidget#Central {
    background-color: #121418;
    color: #e8e8ea;
    font-family: 'Segoe UI', 'Noto Sans Arabic', Tahoma, sans-serif;
}
#TopBar {
    background-color: #181b21;
    border-bottom: 1px solid #262a34;
}
#Title {
    font-size: 20px;
    font-weight: 800;
    color: #ffd24d;
}
#PathBtn {
    background: transparent;
    border: none;
    color: #7b8294;
    font-size: 11px;
    text-align: right;
    padding: 0;
}
#PathBtn:hover {
    color: #ffd24d;
    text-decoration: underline;
}
#FilterBtn {
    background-color: #1e222a;
    border: 1px solid #2d3340;
    border-radius: 8px;
    padding: 6px 13px;
    font-size: 12px;
    font-weight: 600;
    color: #8b92a2;
}
#FilterBtn:hover {
    color: #e8e8ea;
    border-color: #404758;
}
#FilterBtn:checked {
    background-color: #ffd24d;
    color: #121418;
    border-color: #ffd24d;
}
#StatusChip {
    background-color: #1a1d24;
    border: 1px solid #282d38;
    border-radius: 6px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 600;
    color: #7b8294;
}
#StatusChip:checked {
    background-color: #2a3140;
    border-color: #ffd24d;
    color: #ffd24d;
}
QLineEdit {
    background-color: #1c2028;
    border: 1px solid #2d3340;
    border-radius: 8px;
    padding: 7px 12px;
    color: #f0f0f2;
    font-size: 13px;
}
QLineEdit:focus {
    border: 1px solid #ffd24d;
    background-color: #202530;
}
QComboBox {
    background-color: #1c2028;
    border: 1px solid #2d3340;
    border-radius: 8px;
    padding: 6px 12px;
    color: #d8dbe2;
    font-size: 12px;
    font-weight: 600;
}
QComboBox:focus, QComboBox:hover {
    border-color: #ffd24d;
}
QComboBox QAbstractItemView {
    background-color: #1c2028;
    color: #e8e8ea;
    border: 1px solid #2d3340;
    selection-background-color: #ffd24d;
    selection-color: #121418;
}
QPushButton#ActionBtn {
    background-color: #1e222a;
    border: 1px solid #2d3340;
    border-radius: 8px;
    padding: 6px 12px;
    font-size: 12px;
    font-weight: 600;
    color: #d8dbe2;
}
QPushButton#ActionBtn:hover {
    border-color: #ffd24d;
    color: #ffd24d;
    background-color: #242934;
}

QScrollArea, #Viewport, #Container {
    background-color: #121418;
    border: none;
}
QScrollBar:vertical {
    background-color: #121418;
    width: 10px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background-color: #2d3340;
    border-radius: 5px;
    min-height: 40px;
}
QScrollBar::handle:vertical:hover {
    background-color: #ffd24d;
}
QScrollBar::add-line, QScrollBar::sub-line {
    height: 0;
}

#Card {
    background-color: #181b22;
    border: 1px solid #242833;
    border-radius: 14px;
}
#Card:hover {
    border: 1px solid #ffd24d;
    background-color: #1d212a;
}
#PosterContainer {
    background-color: #0d0f13;
    border-radius: 10px;
}
#BadgeOverlay {
    background-color: rgba(18, 20, 26, 0.9);
    border-radius: 6px;
    padding: 3px 7px;
    font-size: 10px;
    font-weight: 700;
}
#RatingBadge {
    color: #ffd24d;
    border: 1px solid rgba(255, 210, 77, 0.4);
}
#CatBadge {
    color: #90caf9;
    border: 1px solid rgba(144, 202, 249, 0.35);
}
#CardTitle {
    font-size: 13px;
    font-weight: 700;
    color: #f2f2f5;
    line-height: 1.3;
}
#CardMeta {
    color: #7b8294;
    font-size: 11px;
}
QProgressBar {
    background-color: #242833;
    border: none;
    border-radius: 4px;
    height: 7px;
}
QProgressBar::chunk {
    background-color: #ffd24d;
    border-radius: 4px;
}
QProgressBar#Done::chunk {
    background-color: #2ec4b6;
}
#ProgressLabel {
    font-size: 11px;
    font-weight: 600;
    color: #b5bac7;
}
QPushButton#PlayBtn {
    background-color: #ffd24d;
    color: #121418;
    border: none;
    border-radius: 8px;
    padding: 7px 10px;
    font-size: 12px;
    font-weight: 700;
}
QPushButton#PlayBtn:hover {
    background-color: #ffe07d;
}
QPushButton#SmallBtn {
    background-color: #20242d;
    border: 1px solid #2d3340;
    border-radius: 8px;
    padding: 6px 9px;
    font-size: 11px;
    font-weight: 600;
    color: #a6adba;
}
QPushButton#SmallBtn:hover {
    border-color: #ffd24d;
    color: #ffd24d;
}
"""


# ------------------------------------------------------------------ config

def load_config():
    cfg = {"AnimeRoot": DEFAULT_ROOT}
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, encoding="utf-8-sig") as f:
                for line in f:
                    line = line.strip()
                    if "=" in line and not line.startswith("["):
                        k, v = line.split("=", 1)
                        cfg[k.strip()] = v.strip()
        except OSError:
            pass
    # التأكد من صحة المجلد الرئيسي
    if not os.path.exists(cfg.get("AnimeRoot", "")):
        cfg["AnimeRoot"] = DEFAULT_ROOT
    return cfg


def save_config(cfg):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8-sig") as f:
            f.write("[Settings]\r\n")
            for k, v in cfg.items():
                f.write(f"{k}={v}\r\n")
    except OSError:
        pass


# ------------------------------------------------------------------ helpers

def read_ini_section(path, section):
    """يقرأ قسمًا من ملف INI مع دعم ترميزات مختلفة."""
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return {}
    text = None
    for enc in ("utf-16", "utf-8-sig", "cp1256", "cp1252", "latin-1"):
        try:
            text = data.decode(enc)
            break
        except (UnicodeError, LookupError):
            continue
    if text is None:
        return {}
    out, cur = {}, None
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("[") and line.endswith("]"):
            cur = line[1:-1].strip()
            continue
        if cur == section and "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def natural_key(text):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(text))]


def ext_of(name):
    return os.path.splitext(name)[1].lower()


def format_size(bytes_num):
    if bytes_num < 1024 * 1024:
        return f"{bytes_num // 1024} KB"
    if bytes_num < 1024 * 1024 * 1024:
        return f"{bytes_num / (1024 * 1024):.1f} MB"
    return f"{bytes_num / (1024 * 1024 * 1024):.2f} GB"


def list_videos(series_dir):
    """جمع كل ملفات الفيديو داخل المجلد ومستوياته الفرعية (المواسم)."""
    found = []
    try:
        entries = list(os.scandir(series_dir))
    except OSError:
        return found
    for e in entries:
        if e.is_file() and ext_of(e.name) in VIDEO_EXTS:
            try:
                sz = e.stat().st_size
            except OSError:
                sz = 0
            found.append({
                "path": e.path,
                "name": e.name,
                "rel": e.name,
                "folder": series_dir,
                "size": sz,
            })
    for e in entries:
        if e.is_dir():
            try:
                for f in os.scandir(e.path):
                    if f.is_file() and ext_of(f.name) in VIDEO_EXTS:
                        try:
                            sz = f.stat().st_size
                        except OSError:
                            sz = 0
                        found.append({
                            "path": f.path,
                            "name": f.name,
                            "rel": os.path.join(e.name, f.name),
                            "folder": e.path,
                            "size": sz,
                        })
            except OSError:
                continue
    found.sort(key=lambda x: natural_key(x["rel"]))
    return found


def resolve_icon(series_dir):
    """أيقونة المجلد المتفعّلة من desktop.ini / *.ico، أو أقرب صورة."""
    desktop = os.path.join(series_dir, "desktop.ini")
    if os.path.exists(desktop):
        try:
            with open(desktop, "rb") as f:
                data = f.read()
            if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
                raw = data.decode("utf-16", errors="replace")
            elif data[:3] == b"\xef\xbb\xbf":
                raw = data.decode("utf-8-sig", errors="replace")
            else:
                try:
                    raw = data.decode("utf-8")
                except UnicodeDecodeError:
                    raw = data.decode("latin-1", errors="ignore")
            for line in raw.splitlines():
                if line.strip().lower().startswith("iconresource="):
                    icon_file = line.split("=", 1)[1].split(",")[0].strip()
                    candidate = os.path.join(series_dir, icon_file)
                    if os.path.exists(candidate):
                        return candidate
        except OSError:
            pass
    try:
        entries = list(os.scandir(series_dir))
    except OSError:
        return None
    icos = sorted(e.path for e in entries if e.is_file() and e.name.lower().endswith(".ico"))
    if icos:
        return icos[0]
    imgs = [e.path for e in entries if e.is_file() and ext_of(e.name) in IMAGE_EXTS]
    if not imgs:
        return None
    name_low = os.path.basename(series_dir).lower()
    cover = [p for p in imgs if "cover" in os.path.basename(p).lower()]
    if cover:
        return sorted(cover)[0]
    named = [p for p in imgs if name_low.split()[0] in os.path.basename(p).lower()] if name_low else []
    if named:
        return sorted(named)[0]
    return sorted(imgs)[0]


def parse_story(series_dir):
    """قراءة التقييم والقصة من ملفات .txt إن وُجدت."""
    info = {}
    try:
        txts = [
            e.path
            for e in os.scandir(series_dir)
            if e.is_file() and e.name.lower().endswith(".txt")
        ]
    except OSError:
        return info
    for p in txts:
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if ":" not in line:
                        continue
                    label, val = line.split(":", 1)
                    val = val.strip()
                    if "تقييم" in label and re.match(r"^\d+(\.\d+)?$", val):
                        info["rating"] = val
                    elif "حلقات" in label and re.match(r"^\d+$", val):
                        info["episodes"] = val
                    elif "title_en" not in info and re.search(r"[A-Za-z]{3}", val) and not re.match(r"^\d", val) and "http" not in val.lower():
                        # عنوان إنجليزي احتياطي (يُستخدم للبحث في AniList عند الأسماء العربية)
                        info["title_en"] = val
        except OSError:
            continue
    return info


def find_ahk():
    cands = []
    try:
        import winreg

        k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\AutoHotkey")
        install, _ = winreg.QueryValueEx(k, "InstallDir")
        cands += [
            os.path.join(install, "AutoHotkeyU64.exe"),
            os.path.join(install, "AutoHotkey.exe"),
        ]
    except OSError:
        pass
    cands += [
        r"C:\Program Files\AutoHotkey\AutoHotkeyU64.exe",
        r"C:\Program Files\AutoHotkey\AutoHotkey.exe",
    ]
    for c in cands:
        if os.path.exists(c):
            return c
    return None


def launch_series(target_dir, specific_file=None):
    """تشغيل مشغل VLC عبر VlcPlayList.ahk."""
    ahk = find_ahk()
    script = os.path.join(SCRIPTS_DIR, "VlcPlayList.ahk")
    if ahk and os.path.exists(script):
        cmd = [ahk, script, target_dir]
        if specific_file:
            cmd.append(specific_file)
        subprocess.Popen(cmd)
        return True
    return False


def match_history_entry(series_path, series_name, videos, history):
    """ربط مرن وحتمي مع VlcHistory.ini يطابق المسار/الموسم بدقة ويفضّل التقدّم الأعلى."""
    if not history:
        return None, "", ""
    series_low = series_path.replace("/", "\\").lower()
    series_name_low = series_name.lower()
    history_items = [
        (hk.replace("/", "\\").lower(), hv)
        for hk, hv in history.items()
        if hv
    ]

    # 1) فحص المسار التام للمسلسل أو مجلدات مواسمه (ترتيب حتمي حسب فهرس الفيديو)
    exact_matches = []
    exact_fallback = None
    for hk_low, hv in history_items:
        matched_any = False
        for idx, v in enumerate(videos):
            if v["folder"].lower() == hk_low:
                matched_any = True
                if v["name"] == hv:
                    exact_matches.append((idx, hk_low, hv))
        if hk_low == series_low:
            matched_any = True
            for idx, v in enumerate(videos):
                if v["name"] == hv:
                    exact_matches.append((idx, v["folder"].lower(), hv))
        if matched_any and exact_fallback is None:
            exact_fallback = (hk_low, hv)
    if exact_matches:
        return max(exact_matches, key=lambda m: (m[0], m[1]))
    if exact_fallback is not None:
        return None, exact_fallback[0], exact_fallback[1]

    # 2) فحص اسم المجلد في المسار (للمجلدات المنقولة بين التصنيفات)
    moved_matches = []
    moved_fallback = None
    for hk_low, hv in history_items:
        parts = [part for part in hk_low.split("\\") if part]
        if series_name_low in parts:
            leaf = parts[-1] if parts else ""
            sub_matches = [
                (idx, v["folder"].lower(), hv)
                for idx, v in enumerate(videos)
                if v["name"] == hv and os.path.basename(v["folder"]).lower() == leaf
            ]
            if sub_matches:
                moved_matches.extend(sub_matches)
            else:
                for idx, v in enumerate(videos):
                    if v["name"] == hv:
                        moved_matches.append((idx, v["folder"].lower(), hv))
            if moved_fallback is None:
                moved_fallback = (hk_low, hv)
    if moved_matches:
        return max(moved_matches, key=lambda m: (m[0], m[1]))
    if moved_fallback is not None:
        return None, moved_fallback[0], moved_fallback[1]

    return None, "", ""


def match_history(series_path, series_name, videos, history):
    """ربط مرن مع VlcHistory.ini: يطابق المسار التام أو اسم المجلد حتى لو نُقل."""
    _idx, _folder, last_file = match_history_entry(series_path, series_name, videos, history)
    return last_file


def load_high_res_pixmap(icon_path):
    """تحميل الأيقونة بأعلى دقة متوفرة (256x256) بدل Thumbnail 16x16."""
    if not icon_path or not os.path.exists(icon_path):
        return None
    lower = icon_path.lower()
    if lower.endswith(".ico"):
        icon = QIcon(icon_path)
        sizes = icon.availableSizes()
        if sizes:
            max_s = max(sizes, key=lambda s: s.width() * s.height())
            return icon.pixmap(max_s)
        return icon.pixmap(256, 256)
    pm = QPixmap(icon_path)
    if not pm.isNull():
        return pm
    return None


# ------------------------------------------------------------------ UI Components

class EpisodeDialog(QDialog):
    """نافذة أنيقة لاختيار وتشغيل حلقة بعينها."""

    def __init__(self, parent, data, on_play_episode):
        super().__init__(parent)
        self.data = data
        self.on_play_episode = on_play_episode
        self.setWindowTitle(f"قائمة الحلقات — {data['name']}")
        self.resize(620, 500)
        self.setLayoutDirection(Qt.RightToLeft)
        self.setStyleSheet(THEME)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 18, 18, 18)
        lay.setSpacing(12)

        header = QHBoxLayout()
        title_lbl = QLabel(data["name"])
        title_lbl.setStyleSheet("font-size: 15px; font-weight: 700; color: #ffd24d;")
        header.addWidget(title_lbl)
        header.addStretch()
        count_lbl = QLabel(f"إجمالي الحلقات: {data['total']}")
        count_lbl.setStyleSheet("color: #8b92a2; font-size: 12px;")
        header.addWidget(count_lbl)
        lay.addLayout(header)

        self.list_widget = QListWidget()
        self.list_widget.setStyleSheet("""
            QListWidget {
                background-color: #181b22;
                border: 1px solid #282d38;
                border-radius: 10px;
                padding: 6px;
            }
            QListWidget::item {
                background-color: #1e222a;
                border-radius: 8px;
                padding: 10px 12px;
                margin: 3px 0px;
                color: #e8e8ea;
            }
            QListWidget::item:hover {
                background-color: #262c37;
                color: #ffd24d;
            }
            QListWidget::item:selected {
                background-color: #333a4a;
                color: #ffd24d;
            }
        """)

        last_name = data["last"]
        last_folder = data.get("last_folder", "")
        for i, vid in enumerate(data["videos"]):
            item = QListWidgetItem()
            is_last = (vid["name"] == last_name) and (not last_folder or vid["folder"].lower() == last_folder)
            marker = "  ⭐ [آخر ما شاهدت]" if is_last else ""
            num = f"الحلقة {i + 1:02d}"
            sz_str = format_size(vid["size"])
            item.setText(f"{num} — {vid['name']}   ({sz_str}){marker}")
            if is_last:
                item.setForeground(QColor("#ffd24d"))
            item.setData(Qt.UserRole, vid)
            self.list_widget.addItem(item)

        self.list_widget.itemDoubleClicked.connect(self._item_activated)
        lay.addWidget(self.list_widget)

        btns = QHBoxLayout()
        play_btn = QPushButton("▶ تشغيل الحلقة المحددة")
        play_btn.setObjectName("PlayBtn")
        play_btn.clicked.connect(self._play_selected)
        close_btn = QPushButton("إغلاق")
        close_btn.setObjectName("ActionBtn")
        close_btn.clicked.connect(self.accept)
        btns.addWidget(play_btn)
        btns.addStretch()
        btns.addWidget(close_btn)
        lay.addLayout(btns)

    def _play_selected(self):
        item = self.list_widget.currentItem()
        if item:
            vid = item.data(Qt.UserRole)
            self.on_play_episode(self.data, vid)
            self.accept()

    def _item_activated(self, item):
        vid = item.data(Qt.UserRole)
        self.on_play_episode(self.data, vid)
        self.accept()


class SeriesCard(QFrame):
    def __init__(self, data, on_play, on_open, on_episodes, on_link):
        super().__init__()
        self.setObjectName("Card")
        self.data = data
        self.on_play = on_play
        self.on_open = on_open
        self.on_episodes = on_episodes
        self.on_link = on_link
        self.setFixedWidth(CARD_WIDTH)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)

        # 1) حاوية البوستر + شارات التصنيف والتقييم
        poster_box = QFrame()
        poster_box.setObjectName("PosterContainer")
        poster_box.setFixedHeight(POSTER_HEIGHT)
        p_lay = QVBoxLayout(poster_box)
        p_lay.setContentsMargins(6, 6, 6, 6)

        poster_lbl = QLabel()
        poster_lbl.setAlignment(Qt.AlignCenter)
        al = data.get("anilist") or {}
        matched = al.get("matched") or {}
        poster_path = al.get("image_path") or data.get("icon")
        pix = load_high_res_pixmap(poster_path)
        if pix:
            poster_lbl.setPixmap(
                pix.scaled(
                    CARD_WIDTH - 24,
                    POSTER_HEIGHT - 12,
                    Qt.KeepAspectRatio,
                    Qt.SmoothTransformation,
                )
            )
        else:
            # بوستر افتراضي بالحرف الأول
            def_pm = QPixmap(CARD_WIDTH - 24, POSTER_HEIGHT - 12)
            def_pm.fill(QColor("#161820"))
            p = QPainter(def_pm)
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QColor("#ffd24d"))
            p.setFont(QFont("Segoe UI", 48, QFont.Bold))
            letter = (data["name"].strip()[:1] or "🎬").upper()
            p.drawText(def_pm.rect(), Qt.AlignCenter, letter)
            p.end()
            poster_lbl.setPixmap(def_pm)

        p_lay.addWidget(poster_lbl)
        lay.addWidget(poster_box)

        # شارات التصنيف والتقييم فوق تفاصيل الكرت
        badges_row = QHBoxLayout()
        badges_row.setSpacing(6)
        cat_lbl = QLabel(data["category"])
        cat_lbl.setObjectName("BadgeOverlay")
        cat_lbl.setProperty("type", "cat")
        cat_lbl.setStyleSheet("color: #90caf9; border: 1px solid rgba(144, 202, 249, 0.4);")
        badges_row.addWidget(cat_lbl)

        if data["folder_status"] and data["folder_status"] != "عام":
            st_lbl = QLabel(data["folder_status"])
            st_lbl.setObjectName("BadgeOverlay")
            st_lbl.setStyleSheet("color: #a5d6a7; border: 1px solid rgba(165, 214, 167, 0.4);")
            badges_row.addWidget(st_lbl)

        badges_row.addStretch()

        if matched.get("average_score"):
            rate_lbl = QLabel(f"★ {matched['average_score'] / 10:.1f}")
            rate_lbl.setObjectName("BadgeOverlay")
            rate_lbl.setStyleSheet("color: #ffd24d; border: 1px solid rgba(255, 210, 77, 0.4);")
            rate_lbl.setToolTip("تقييم AniList")
            badges_row.addWidget(rate_lbl)
        elif data["rating"]:
            rate_lbl = QLabel(f"⭐ {data['rating']}")
            rate_lbl.setObjectName("BadgeOverlay")
            rate_lbl.setStyleSheet("color: #ffd24d; border: 1px solid rgba(255, 210, 77, 0.4);")
            badges_row.addWidget(rate_lbl)

        lay.addLayout(badges_row)

        # 2) العنوان مع سطرين وتلميح كامل
        title_lbl = QLabel(data["name"])
        title_lbl.setObjectName("CardTitle")
        title_lbl.setWordWrap(True)
        if matched.get("title"):
            title_lbl.setToolTip(
                f"{data['name']}\nAniList: {matched['title']} ({matched.get('year') or '—'})"
            )
        else:
            title_lbl.setToolTip(data["name"])
        title_lbl.setMinimumHeight(38)
        title_lbl.setMaximumHeight(44)
        lay.addWidget(title_lbl)

        # 3) شريط التقدّم بصيغة عربية طبيعية (BiDi Safe)
        total, watched = data["total"], data["watched"]
        pct = int((watched / total) * 100) if total else 0
        
        prog_bar = QProgressBar()
        prog_bar.setRange(0, 100)
        prog_bar.setValue(pct)
        prog_bar.setTextVisible(False)
        if watched >= total and total > 0:
            prog_bar.setObjectName("Done")
        lay.addWidget(prog_bar)

        if total == 0:
            prog_text = "لا توجد ملفات فيديو"
        elif total == 1:
            prog_text = "فيلم (مشاهد ✔)" if watched >= 1 else "فيلم كامل"
        elif watched >= total:
            prog_text = f"مكتمل ({total} حلقة) ✔"
        elif watched == 0:
            prog_text = f"لم تبدأ بعد · {total} حلقة"
        else:
            prog_text = f"الحلقة {watched} من {total} ({pct}%)"

        prog_lbl = QLabel(prog_text)
        prog_lbl.setObjectName("ProgressLabel")
        lay.addWidget(prog_lbl)

        # 4) آخر حلقة مشاهدة
        if data["last"]:
            clean_last = os.path.splitext(data["last"])[0]
            if len(clean_last) > 32:
                clean_last = clean_last[:30] + "…"
            last_text = f"آخر مشاهدة: {clean_last}"
        else:
            last_text = "جاهز للمشاهدة"
        last_lbl = QLabel(last_text)
        last_lbl.setObjectName("CardMeta")
        last_lbl.setToolTip(data["last"])
        lay.addWidget(last_lbl)

        lay.addStretch()

        # 5) أزرار التشغيل والتحكم
        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)

        play_btn = QPushButton()
        play_btn.setObjectName("PlayBtn")
        play_btn.setCursor(Qt.PointingHandCursor)
        if total == 0:
            play_btn.setText("فارغ")
            play_btn.setEnabled(False)
        elif watched >= total and total > 0:
            play_btn.setText("🔄 إعادة")
        elif watched > 0:
            play_btn.setText("▶ متابعة")
        else:
            play_btn.setText("▶ بدء")
        play_btn.clicked.connect(lambda: self.on_play(self.data))
        btn_row.addWidget(play_btn, 1)

        if total > 1:
            ep_btn = QPushButton("☰")
            ep_btn.setObjectName("SmallBtn")
            ep_btn.setToolTip("قائمة الحلقات")
            ep_btn.setCursor(Qt.PointingHandCursor)
            ep_btn.clicked.connect(lambda: self.on_episodes(self.data))
            btn_row.addWidget(ep_btn)

        folder_btn = QPushButton("📁")
        folder_btn.setObjectName("SmallBtn")
        folder_btn.setToolTip("فتح المجلد في المستكشف")
        folder_btn.setCursor(Qt.PointingHandCursor)
        folder_btn.clicked.connect(lambda: self.on_open(self.data))
        btn_row.addWidget(folder_btn)

        link_btn = QPushButton("🔗")
        link_btn.setObjectName("SmallBtn")
        link_btn.setCursor(Qt.PointingHandCursor)
        link_btn.setToolTip(
            "فتح صفحة AniList"
            if matched.get("site_url")
            else "ربط هذا العمل بـ AniList"
        )
        link_btn.clicked.connect(lambda: self.on_link(self.data))
        btn_row.addWidget(link_btn)

        lay.addLayout(btn_row)


class AniListWorker(QThread):
    """مطابقة الأعمال مع AniList في الخلفية دون تجميد الواجهة."""

    progress = Signal(int, int, str)

    def __init__(self, targets):
        super().__init__()
        self.targets = targets  # [(path, name, hint), ...]
        self.entries = {}
        self.cancel = False

    def run(self):
        total = len(self.targets)
        for i, (path, name, hint) in enumerate(self.targets, 1):
            if self.cancel:
                break
            try:
                self.entries[AL.cache_key(path)] = AL.build_entry(path, name, hint)
            except Exception:
                pass
            self.progress.emit(i, total, name)


class AniListDialog(QDialog):
    """اختيار يدوي ذكي من نتائج AniList عند غموض المطابقة."""

    def __init__(self, parent, data, on_saved):
        super().__init__(parent)
        self.data = data
        self.on_saved = on_saved
        self.candidates = []
        self.setWindowTitle(f"ربط AniList — {data['name']}")
        self.resize(700, 540)
        self.setLayoutDirection(Qt.RightToLeft)
        self.setStyleSheet(THEME)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 18, 18, 18)
        lay.setSpacing(12)

        title = QLabel(f"اختر العمل المطابق لـ: {data['name']}")
        title.setStyleSheet("font-size: 15px; font-weight: 700; color: #ffd24d;")
        title.setWordWrap(True)
        lay.addWidget(title)

        hint = data.get("title_hint", "")
        sub = QLabel(
            f"عنوان إنجليزي مقترح من ملف القصة: {hint}"
            if hint
            else "يبحث في AniList بالاسم اللاتيني المستخرج من اسم المجلد."
        )
        sub.setStyleSheet("color: #8b92a2; font-size: 11px;")
        sub.setWordWrap(True)
        lay.addWidget(sub)

        search_row = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("ابحث في AniList… (يمكنك تصحيح الاسم يدوياً)")
        self.search_edit.setText(self._default_query())
        self.search_edit.returnPressed.connect(lambda: self._search(self.search_edit.text()))
        search_btn = QPushButton("بحث")
        search_btn.setObjectName("ActionBtn")
        search_btn.clicked.connect(lambda: self._search(self.search_edit.text()))
        search_row.addWidget(self.search_edit, 1)
        search_row.addWidget(search_btn)
        lay.addLayout(search_row)

        self.list_widget = QListWidget()
        self.list_widget.setStyleSheet("""
            QListWidget {
                background-color: #181b22;
                border: 1px solid #282d38;
                border-radius: 10px;
                padding: 6px;
            }
            QListWidget::item {
                background-color: #1e222a;
                border-radius: 8px;
                padding: 10px 12px;
                margin: 3px 0px;
                color: #e8e8ea;
            }
            QListWidget::item:hover {
                background-color: #262c37;
                color: #ffd24d;
            }
            QListWidget::item:selected {
                background-color: #333a4a;
                color: #ffd24d;
            }
        """)
        self.list_widget.itemDoubleClicked.connect(lambda _: self._link())
        lay.addWidget(self.list_widget, 1)

        btns = QHBoxLayout()
        link_btn = QPushButton("🔗 ربط المحدد")
        link_btn.setObjectName("PlayBtn")
        link_btn.clicked.connect(self._link)
        open_btn = QPushButton("فتح صفحة AniList")
        open_btn.setObjectName("ActionBtn")
        open_btn.clicked.connect(self._open_site)
        close_btn = QPushButton("إغلاق")
        close_btn.setObjectName("ActionBtn")
        close_btn.clicked.connect(self.accept)
        btns.addWidget(link_btn)
        btns.addWidget(open_btn)
        btns.addStretch()
        btns.addWidget(close_btn)
        lay.addLayout(btns)

        self._search(self.search_edit.text())

    def _default_query(self):
        name = self.data["name"]
        hint = self.data.get("title_hint", "")
        query = AL.TitleProcessor.clean_title(name, preserve_season_movie=True)[0]
        if not query and hint:
            query = AL.TitleProcessor.clean_title(hint, preserve_season_movie=True)[0]
        return query

    def _search(self, query=None):
        self.list_widget.clear()
        self.candidates = []
        if query is None:
            query = self._default_query()
        query = (query or "").strip()
        if not query:
            self.list_widget.addItem(
                QListWidgetItem("اكتب اسمًا للبحث أو أضف عنوانًا إنجليزياً في ملف القصة.")
            )
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.candidates = AL.search_anilist(query)
            if not self.candidates:
                self.candidates, _ = AL.search_with_fallback(query, "")
        finally:
            QApplication.restoreOverrideCursor()
        if not self.candidates:
            self.list_widget.addItem(
                QListWidgetItem("لم يتم العثور على نتائج — جرّب صيغة أخرى (مثل Ousama Game).")
            )
            return
        best, _ = AL.find_best_match(query, self.candidates)
        if best:
            self.candidates.sort(key=lambda c: 0 if c.get("id") == best.get("id") else 1)
        for c in self.candidates:
            year = c.get("year") or "—"
            ep = c.get("episodes")
            ep_s = f"{ep} حلقة" if ep else (c.get("format") or "")
            score = c.get("average_score")
            sc = f"  ★ {score / 10:.1f}" if score else ""
            item = QListWidgetItem(f"{c.get('title', '')}   ({year})   {ep_s}{sc}")
            item.setData(Qt.UserRole, c)
            self.list_widget.addItem(item)
        if self.list_widget.count():
            self.list_widget.setCurrentRow(0)

    def _link(self):
        item = self.list_widget.currentItem()
        if not item:
            return
        chosen = item.data(Qt.UserRole)
        if not chosen:
            return
        AL.set_manual_match(self.data["path"], self.data["name"], chosen, self.candidates)
        self.on_saved()
        self.accept()

    def _open_site(self):
        item = self.list_widget.currentItem()
        if not item:
            return
        chosen = item.data(Qt.UserRole) or {}
        if chosen.get("site_url"):
            webbrowser.open(chosen["site_url"])


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("FlxAHK — متابعة الأنمي والمسلسلات")
        self.resize(1160, 800)
        self.setLayoutDirection(Qt.RightToLeft)
        self.setStyleSheet(THEME)

        self.cfg = load_config()
        self.items = []
        self.active_category = "all"
        self.active_status = "all"
        self.cols = 4

        central = QWidget()
        central.setObjectName("Central")
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---------------- شريط الرأس ----------------
        top = QFrame()
        top.setObjectName("TopBar")
        tl = QVBoxLayout(top)
        tl.setContentsMargins(20, 14, 20, 14)
        tl.setSpacing(10)

        # السطر الأول: العنوان + المسار + أزرار التصنيفات
        h1 = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        title = QLabel("🍿 متابعة الأنمي والمسلسلات")
        title.setObjectName("Title")
        title_box.addWidget(title)
        self.path_btn = QPushButton(self.cfg["AnimeRoot"])
        self.path_btn.setObjectName("PathBtn")
        self.path_btn.setToolTip("انقر لتغيير المجلد الرئيسي")
        self.path_btn.setCursor(Qt.PointingHandCursor)
        self.path_btn.clicked.connect(self.change_root)
        title_box.addWidget(self.path_btn)
        h1.addLayout(title_box)

        self.al_stat = QLabel("")
        self.al_stat.setStyleSheet("color: #8b92a2; font-size: 11px;")
        self.al_stat.setToolTip("عدد أعمال الأنمي المربوطة بـ AniList")
        h1.addWidget(self.al_stat)

        h1.addStretch()

        # أزرار تصنيفات الوسائط الرئيسية
        self.cat_group = QButtonGroup(self)
        self.cat_group.setExclusive(True)
        self.cat_chips = {}
        for code, label, icon in [
            ("all", "الكل", "📁"),
            ("anime", "أنمي", "🍿"),
            ("series", "مسلسلات", "🎬"),
            ("movies", "أفلام", "📽️"),
            ("cartoons", "كرتون", "🎨"),
        ]:
            btn = QPushButton(f"{icon} {label}")
            btn.setObjectName("FilterBtn")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _=False, c=code: self.set_category(c))
            self.cat_group.addButton(btn)
            self.cat_chips[code] = btn
            h1.addWidget(btn)
        self.cat_chips["all"].setChecked(True)

        tl.addLayout(h1)

        # السطر الثاني: شريط البحث + الترتيب + فلاتر الحالة + الأزرار
        h2 = QHBoxLayout()
        h2.setSpacing(8)

        self.search = QLineEdit()
        self.search.setPlaceholderText("🔍  بحث بالاسم أو التصنيف...")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.refresh_grid)
        h2.addWidget(self.search, 1)

        # رقاقات حالة المشاهدة
        self.status_group = QButtonGroup(self)
        self.status_group.setExclusive(True)
        self.status_chips = {}
        for code, label in [
            ("all", "الكل"),
            ("watching", "قيد المشاهدة"),
            ("unwatched", "لم تبدأ"),
            ("completed", "مكتملة"),
        ]:
            btn = QPushButton(label)
            btn.setObjectName("StatusChip")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _=False, c=code: self.set_status(c))
            self.status_group.addButton(btn)
            self.status_chips[code] = btn
            h2.addWidget(btn)
        self.status_chips["all"].setChecked(True)

        self.sort = QComboBox()
        self.sort.addItems([
            "الأحدث مشاهدة",
            "الأعلى تقييماً ⭐",
            "الاسم (أ - ي)",
            "الاسم (ي - أ)",
            "الأكثر إكمالاً",
            "الأقل إكمالاً",
        ])
        self.sort.currentIndexChanged.connect(self.refresh_grid)
        h2.addWidget(self.sort)

        refresh_btn = QPushButton("⟳ تحديث")
        refresh_btn.setObjectName("ActionBtn")
        refresh_btn.setCursor(Qt.PointingHandCursor)
        refresh_btn.clicked.connect(self.reload)
        h2.addWidget(refresh_btn)

        change_btn = QPushButton("📁 تغيير المجلد")
        change_btn.setObjectName("ActionBtn")
        change_btn.setCursor(Qt.PointingHandCursor)
        change_btn.clicked.connect(self.change_root)
        h2.addWidget(change_btn)

        self.al_btn = QPushButton("🔗 ربط AniList")
        self.al_btn.setObjectName("ActionBtn")
        self.al_btn.setCursor(Qt.PointingHandCursor)
        self.al_btn.setToolTip("مطابقة أعمال الأنمي غير المربوطة مع AniList (كاش + أغلفة)")
        self.al_btn.clicked.connect(lambda: self.match_all(force=False))
        h2.addWidget(self.al_btn)

        self.al_force_btn = QPushButton("↻")
        self.al_force_btn.setObjectName("ActionBtn")
        self.al_force_btn.setCursor(Qt.PointingHandCursor)
        self.al_force_btn.setToolTip("إعادة ربط كل الأعمال (تجاهل الكاش)")
        self.al_force_btn.clicked.connect(lambda: self.match_all(force=True))
        h2.addWidget(self.al_force_btn)

        self._al_worker = None

        tl.addLayout(h2)
        root.addWidget(top)

        # ---------------- منطقة الكروت ----------------
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.viewport().setObjectName("Viewport")
        
        self.container = QWidget()
        self.container.setObjectName("Container")
        self.grid = QGridLayout(self.container)
        self.grid.setContentsMargins(18, 18, 18, 18)
        self.grid.setSpacing(14)
        
        self.scroll.setWidget(self.container)
        root.addWidget(self.scroll, 1)

        self._last_history_mtime = None
        self._pending_reload = False
        self.reload()

    # ---------- أحداث ونافذة ----------

    @staticmethod
    def _history_mtime():
        try:
            return os.path.getmtime(VLC_HISTORY)
        except OSError:
            return None

    def resizeEvent(self, event):
        """تكييف أعمدة الشبكة مع حجم النافذة تلقائيًا."""
        super().resizeEvent(event)
        avail = self.width() - 40
        new_cols = max(2, min(6, avail // (CARD_WIDTH + 14)))
        if new_cols != self.cols:
            self.cols = new_cols
            self.refresh_grid()

    def changeEvent(self, event):
        """تحديث التقدّم تلقائيًا فقط عند تغيّر سجل VLC أو بعد تشغيل حلقة."""
        if event.type() == QEvent.ActivationChange and self.isActiveWindow():
            cur_mtime = self._history_mtime()
            if self._pending_reload or cur_mtime != self._last_history_mtime:
                self.reload()
        super().changeEvent(event)

    def set_category(self, code):
        self.active_category = code
        self.refresh_grid()

    def set_status(self, code):
        self.active_status = code
        self.refresh_grid()

    def reload(self):
        """فحص المجلد بالكامل وسجل VLC."""
        self._pending_reload = False
        self._last_history_mtime = self._history_mtime()
        root = self.cfg["AnimeRoot"]
        self.items = self.scan_all_shows(root)
        self.update_chip_counts()
        self.refresh_grid()

    def change_root(self):
        d = QFileDialog.getExistingDirectory(self, "اختر مجلد الوسائط الرئيسي", self.cfg["AnimeRoot"])
        if d:
            self.cfg["AnimeRoot"] = d
            save_config(self.cfg)
            self.path_btn.setText(d)
            self.reload()

    def scan_all_shows(self, root_dir):
        """فحص شامل للمجلد الرئيسي يدعم البنية الهرمية والتصنيفات الفرعية."""
        shows = []
        if not os.path.exists(root_dir):
            return shows
        history = read_ini_section(VLC_HISTORY, "Folders")
        al_cache = AL.load_cache()
        self._al_cache = al_cache

        def scan_level(current_path):
            try:
                entries = [e for e in os.scandir(current_path) if e.is_dir()]
            except OSError:
                return
            for e in entries:
                name_low = e.name.lower()
                rel = os.path.relpath(e.path, root_dir)
                rel_parts = [p.lower() for p in rel.split(os.sep)]

                # إذا كان مجلد تصنيف أو حالة، نتعمق داخله
                if name_low in CATEGORY_FOLDERS or name_low in STATUS_FOLDERS:
                    scan_level(e.path)
                    continue

                # فحص ملفات الفيديو داخل هذا المجلد ومواسمه
                videos = list_videos(e.path)
                if videos:
                    # تحديد التصنيف
                    cat = "أخرى"
                    if "anime" in rel_parts:
                        cat = "أنمي"
                    elif "series" in rel_parts:
                        cat = "مسلسلات"
                    elif "cartoons" in rel_parts:
                        cat = "كرتون"
                    elif "movies" in rel_parts:
                        cat = "أفلام"

                    # تحديد حالة المجلد الأصلي
                    f_status = "عام"
                    if "completed" in rel_parts:
                        f_status = "مكتمل"
                    elif "watching" in rel_parts:
                        f_status = "قيد المشاهدة"
                    elif "planing" in rel_parts:
                        f_status = "مخطط"
                    elif "broken" in rel_parts:
                        f_status = "تالف"

                    matched_idx, last_folder, last_file = match_history_entry(
                        e.path, e.name, videos, history
                    )
                    watched = (matched_idx + 1) if matched_idx is not None else 0

                    info = parse_story(e.path)
                    al_entry = al_cache.get(AL.cache_key(e.path)) or {}
                    if al_entry.get("name") and al_entry["name"] != e.name:
                        al_entry = {}
                    shows.append({
                        "name": e.name,
                        "path": e.path,
                        "category": cat,
                        "folder_status": f_status,
                        "icon": resolve_icon(e.path),
                        "total": len(videos),
                        "watched": watched,
                        "last": last_file,
                        "last_folder": last_folder,
                        "rating": info.get("rating", ""),
                        "title_hint": info.get("title_en", ""),
                        "anilist": al_entry,
                        "videos": videos,
                    })

        scan_level(root_dir)
        return shows

    def update_chip_counts(self):
        total = len(self.items)
        c_anime = sum(1 for d in self.items if d["category"] == "أنمي")
        c_series = sum(1 for d in self.items if d["category"] == "مسلسلات")
        c_movies = sum(1 for d in self.items if d["category"] == "أفلام")
        c_cartoons = sum(1 for d in self.items if d["category"] == "كرتون")

        self.cat_chips["all"].setText(f"📁 الكل ({total})")
        self.cat_chips["anime"].setText(f"🍿 أنمي ({c_anime})")
        self.cat_chips["series"].setText(f"🎬 مسلسلات ({c_series})")
        self.cat_chips["movies"].setText(f"📽️ أفلام ({c_movies})")
        self.cat_chips["cartoons"].setText(f"🎨 كرتون ({c_cartoons})")

        # حالات المشاهدة
        watching = sum(1 for d in self.items if 0 < d["watched"] < d["total"])
        unwatched = sum(1 for d in self.items if d["watched"] == 0 and d["total"] > 0)
        completed = sum(1 for d in self.items if d["watched"] >= d["total"] and d["total"] > 0)

        self.status_chips["all"].setText(f"الكل ({total})")
        self.status_chips["watching"].setText(f"قيد المشاهدة ({watching})")
        self.status_chips["unwatched"].setText(f"لم تبدأ ({unwatched})")
        self.status_chips["completed"].setText(f"مكتملة ({completed})")

        anime = [d for d in self.items if d.get("category") == "أنمي"]
        linked = sum(1 for d in anime if (d.get("anilist") or {}).get("matched"))
        if hasattr(self, "al_stat"):
            self.al_stat.setText(f"🔗 AniList: {linked}/{len(anime)}")

    def refresh_grid(self):
        while self.grid.count():
            item = self.grid.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

        term = self.search.text().strip().lower()
        data = self.items

        # 1) تصفية التصنيف
        cat_map = {"anime": "أنمي", "series": "مسلسلات", "movies": "أفلام", "cartoons": "كرتون"}
        if self.active_category in cat_map:
            target_cat = cat_map[self.active_category]
            data = [d for d in data if d["category"] == target_cat]

        # 2) تصفية الحالة
        if self.active_status == "watching":
            data = [d for d in data if 0 < d["watched"] < d["total"]]
        elif self.active_status == "unwatched":
            data = [d for d in data if d["watched"] == 0 and d["total"] > 0]
        elif self.active_status == "completed":
            data = [d for d in data if d["watched"] >= d["total"] and d["total"] > 0]

        # 3) البحث
        if term:
            data = [
                d for d in data
                if term in d["name"].lower() or term in d["category"].lower() or term in d["folder_status"].lower()
            ]

        # 4) الترتيب
        idx = self.sort.currentIndex()
        if idx == 0:  # الأحدث مشاهدة
            data.sort(key=lambda d: (1 if d["watched"] > 0 else 0, d["watched"] / d["total"] if d["total"] else 0), reverse=True)
        elif idx == 1:  # الأعلى تقييمًا
            def _rate(d):
                matched = (d.get("anilist") or {}).get("matched") or {}
                avg = matched.get("average_score")
                if avg:
                    return float(avg) / 10.0
                try:
                    return float(d["rating"])
                except (ValueError, TypeError):
                    return 0.0
            data.sort(key=_rate, reverse=True)
        elif idx == 2:  # الاسم أ-ي
            data.sort(key=lambda d: natural_key(d["name"]))
        elif idx == 3:  # الاسم ي-أ
            data.sort(key=lambda d: natural_key(d["name"]), reverse=True)
        elif idx == 4:  # الأكثر إكمالاً
            data.sort(key=lambda d: -(d["watched"] / d["total"] if d["total"] else 0))
        elif idx == 5:  # الأقل إكمالاً
            data.sort(key=lambda d: (d["watched"] / d["total"] if d["total"] else 1))

        # عرض الكروت في الشبكة
        for i, d in enumerate(data):
            card = SeriesCard(
                d, self.play_series, self.open_folder, self.open_episodes, self.open_anilist
            )
            self.grid.addWidget(card, i // self.cols, i % self.cols)

        self.grid.setRowStretch(self.grid.rowCount(), 1)

    # ---------- إجراءات التشغيل ----------

    # ---------- AniList ----------

    def match_all(self, force=False):
        if self._al_worker is not None and self._al_worker.isRunning():
            return
        anime = [d for d in self.items if d.get("category") == "أنمي"]
        targets = []
        for d in anime:
            linked = bool((d.get("anilist") or {}).get("matched"))
            if force or not linked:
                targets.append((d["path"], d["name"], d.get("title_hint", "")))
        self._al_before = sum(1 for d in anime if (d.get("anilist") or {}).get("matched"))
        if not targets:
            QMessageBox.information(
                self,
                "AniList",
                f"كل أعمال الأنمي مربوطة بالفعل ({self._al_before}/{len(anime)}).\n\n"
                "استخدم زر ↻ لإعادة الربط، أو زر 🔗 على أي كرت للربط اليدوي.",
            )
            return
        if force:
            ans = QMessageBox.question(
                self,
                "إعادة ربط AniList",
                f"إعادة مطابقة {len(targets)} عملاً مع AniList (تجاهل الكاش)؟",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return
        self.al_btn.setEnabled(False)
        self.al_force_btn.setEnabled(False)
        self.al_btn.setText("⏳ جارٍ الربط…")
        self._al_worker = AniListWorker(targets)
        self._al_worker.progress.connect(self._on_al_progress)
        self._al_worker.finished.connect(self._on_al_done)
        self._al_progress = QProgressDialog(
            "جارٍ ربط AniList…", "إلغاء", 0, len(targets), self
        )
        self._al_progress.setWindowTitle("ربط AniList")
        self._al_progress.setWindowModality(Qt.WindowModal)
        self._al_progress.setMinimumDuration(0)
        self._al_progress.setValue(0)
        self._al_progress.canceled.connect(self._cancel_al)
        self._al_worker.start()
        self.statusBar().showMessage(f"جارٍ ربط AniList… 0/{len(targets)}")

    def _cancel_al(self):
        if self._al_worker is not None:
            self._al_worker.cancel = True

    def _on_al_progress(self, done, total, name):
        self.statusBar().showMessage(f"جارٍ ربط AniList… {done}/{total} — {name[:40]}")
        prog = getattr(self, "_al_progress", None)
        if prog is not None:
            prog.setMaximum(total)
            prog.setValue(done)
            prog.setLabelText(f"جارٍ ربط AniList… {done}/{total}\n{name[:55]}")

    def _on_al_done(self):
        entries = getattr(self._al_worker, "entries", {}) or {}
        if entries:
            AL.merge_cache(entries)
        if getattr(self, "_al_progress", None):
            self._al_progress.setValue(self._al_progress.maximum())
            self._al_progress.close()
            self._al_progress = None
        self.al_btn.setEnabled(True)
        self.al_force_btn.setEnabled(True)
        self.al_btn.setText("🔗 ربط AniList")
        self._al_worker = None
        self.reload()

        anime = [d for d in self.items if d.get("category") == "أنمي"]
        linked = sum(1 for d in anime if (d.get("anilist") or {}).get("matched"))
        newly = linked - getattr(self, "_al_before", 0)
        still = [d["name"] for d in anime if not (d.get("anilist") or {}).get("matched")]

        msg = f"تم ربط {linked} من {len(anime)} أنمي."
        msg += f"\nجديد هذا التشغيل: {newly}." if newly else "\nلم تتم مطابقة جديدة هذا التشغيل."
        if still:
            shown = "، ".join(n[:38] for n in still[:6])
            if len(still) > 6:
                shown += f" … و{len(still) - 6} أخرى"
            msg += f"\n\nغير مربوط: {shown}"
            msg += "\n\n(غالباً ليست على AniList — استخدم 🔗 للربط اليدوي أو تصحيح الاسم.)"
        QMessageBox.information(self, "نتيجة ربط AniList", msg)

    def open_anilist(self, data):
        matched = (data.get("anilist") or {}).get("matched") or {}
        if matched.get("site_url"):
            webbrowser.open(matched["site_url"])
            return
        dlg = AniListDialog(self, data, self.reload)
        dlg.exec()

    def play_series(self, data):
        """متابعة تلقائية من نقطة التوقف."""
        if not data["total"]:
            QMessageBox.information(self, "تنبيه", "لا توجد ملفات فيديو في هذا المجلد.")
            return
        target_dir = data["path"]
        self._pending_reload = True
        if not launch_series(target_dir):
            self._pending_reload = False
            QMessageBox.warning(
                self, "تعذّر التشغيل", "لم أتمكن من العثور على AutoHotkey أو VlcPlayList.ahk."
            )

    def play_specific_episode(self, data, vid):
        """تشغيل حلقة محددة فورًا عبر تمريرها لـ VlcPlayList."""
        folder = vid["folder"]
        file_name = vid["name"]
        self._pending_reload = True
        if not launch_series(folder, file_name):
            self._pending_reload = False
            QMessageBox.warning(
                self, "تعذّر التشغيل", "لم أتمكن من العثور على AutoHotkey أو VlcPlayList.ahk."
            )

    def open_episodes(self, data):
        """فتح نافذة استعراض واختيار الحلقات."""
        dlg = EpisodeDialog(self, data, self.play_specific_episode)
        dlg.exec()

    def open_folder(self, data):
        subprocess.Popen(["explorer.exe", data["path"]])


def main():
    app = QApplication(sys.argv)
    app.setLayoutDirection(Qt.RightToLeft)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
