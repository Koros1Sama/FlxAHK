# -*- coding: utf-8 -*-
"""
FlxAHK & DynamicCursor - Production Auto-Installer Engine
Automatically extracts and configures cursor packs dropped into D:\\Mouse Cursors\\AutoInstall\\
Supports .zip, .rar, .7z, and unpacked folders with explicit Safe vs Anime categorization.
"""

import os
import sys
import shutil
import zipfile
import subprocess
import re
import time
from PIL import Image

# Ensure access to generate_all_theme_assets
script_dir = os.path.dirname(os.path.abspath(__file__))
flx_dir = r"C:\Users\KorosSama\Documents\GitHub\FlxAHK"
if script_dir not in sys.path:
    sys.path.insert(0, script_dir)
if flx_dir not in sys.path:
    sys.path.insert(0, flx_dir)

from generate_all_theme_assets import (
    parse_inf_strings,
    convert_cursor_to_spritesheet,
    get_hotspot_for_role,
    ROLE_MAP,
    DEFAULT_WINDOWS_CURSORS
)

AUTO_INSTALL_DIR = r"D:\Mouse Cursors\AutoInstall"
INSTALLED_ARCHIVE_DIR = os.path.join(AUTO_INSTALL_DIR, "Installed")
CURSORS_TARGET_DIR = r"D:\Mouse Cursors\Cursors"
LOG_FILE = os.path.join(AUTO_INSTALL_DIR, "install_log.txt")

FLX_THEMES_DIR = r"C:\Users\KorosSama\Documents\GitHub\FlxAHK\Scripts\DynamicCursor\themes"
FLX_PREVIEWS_DIR = r"C:\Users\KorosSama\Documents\GitHub\FlxAHK\Scripts\cursor_previews"
WINRAR_EXE = r"C:\Program Files\WinRAR\WinRAR.exe"

# 14 roles in exact order expected by DynamicCursor
STANDARD_14_ROLES = [
    ("pointer.png",   "pointer"),
    ("link.png",      "link"),
    ("text.png",      "text"),
    ("busy.png",      "busy"),
    ("work.png",      "work"),
    ("cross.png",     "cross"),
    ("alternate.png", "alternate"),
    ("dgn1.png",      "dgn1"),
    ("dgn2.png",      "dgn2"),
    ("horz.png",      "horz"),
    ("vert.png",      "vert"),
    ("move.png",      "move"),
    ("unavail.png",   "unavail"),
    ("help.png",      "help")
]

ROLE_SYNONYMS = {role: synonyms for role, ocr, synonyms in ROLE_MAP}

def log(msg):
    timestamp = time.strftime("[%Y-%m-%d %H:%M:%S]")
    line = f"{timestamp} {msg}"
    print(line)
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass

def find_inf_file(directory):
    for root, _, files in os.walk(directory):
        for f in files:
            if f.lower().endswith('.inf'):
                return os.path.join(root, f)
    return None

def match_files_by_fuzzy(directory):
    all_files = []
    for root, _, files in os.walk(directory):
        for f in files:
            if f.lower().endswith(('.cur', '.ani')):
                all_files.append((f, os.path.join(root, f)))
    
    mapping = {}
    used_files = set()
    
    # Priority matching
    for _, role in STANDARD_14_ROLES:
        synonyms = ROLE_SYNONYMS.get(role, [role])
        matched = None
        for kw in synonyms:
            for fname, fpath in all_files:
                if fpath in used_files:
                    continue
                name_clean = os.path.splitext(fname)[0].lower()
                if re.search(r'\b' + re.escape(kw) + r'\b', name_clean) or kw == name_clean:
                    matched = fpath
                    break
            if matched:
                break
        
        # Second pass: substring match
        if not matched:
            for kw in synonyms:
                for fname, fpath in all_files:
                    if fpath in used_files:
                        continue
                    if kw in fname.lower():
                        matched = fpath
                        break
                if matched:
                    break
                    
        if matched:
            mapping[role] = matched
            used_files.add(matched)
            
    return mapping

def extract_archive(archive_path, extract_to):
    lower = archive_path.lower()
    os.makedirs(extract_to, exist_ok=True)
    
    # 1. Native ZIP
    if lower.endswith('.zip'):
        try:
            with zipfile.ZipFile(archive_path, 'r') as z:
                z.extractall(extract_to)
            return True
        except Exception as e:
            log(f"  Zip extraction exception: {e}, attempting WinRAR fallback...")
            
    # 2. WinRAR for .rar, .7z, or complex zips
    if os.path.exists(WINRAR_EXE):
        try:
            cmd = [WINRAR_EXE, "x", "-ibck", "-y", archive_path, extract_to + "\\"]
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if res.returncode in [0, 1]:
                return True
        except Exception as e:
            log(f"  WinRAR extraction exception: {e}")
            
    # 3. Built-in tar.exe fallback
    try:
        cmd = ["tar.exe", "-xf", archive_path, "-C", extract_to]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if res.returncode == 0:
            return True
    except Exception as e:
        log(f"  tar.exe extraction exception: {e}")
        
    return False

def install_theme_from_folder(folder_path, theme_name=None, category="Anime"):
    if not theme_name:
        theme_name = os.path.basename(os.path.normpath(folder_path))
    
    # Clean theme identifier
    clean_theme_id = re.sub(r'[^a-zA-Z0-9_\-\s]', '', theme_name).strip()
    if not clean_theme_id:
        clean_theme_id = "CustomTheme_" + str(int(time.time()))
        
    log("\n==========================================")
    log(f"📦 Auto-Installing Theme: {clean_theme_id} [Category: {category}]")
    log("==========================================")
    
    inf_path = find_inf_file(folder_path)
    role_file_map = {}
    
    if inf_path:
        log(f"  Found INF installer: {os.path.basename(inf_path)}")
        inf_dir = os.path.dirname(inf_path)
        strings = parse_inf_strings(inf_path)
        for _, role in STANDARD_14_ROLES:
            synonyms = ROLE_SYNONYMS.get(role, [role])
            for syn in synonyms:
                if syn in strings and strings[syn]:
                    p = os.path.join(inf_dir, strings[syn])
                    if os.path.exists(p):
                        role_file_map[role] = p
                        break
            if role not in role_file_map and role in strings and strings[role]:
                p = os.path.join(inf_dir, strings[role])
                if os.path.exists(p):
                    role_file_map[role] = p
    
    # Fallback to fuzzy matcher if missing roles
    if len(role_file_map) < 14:
        log("  Searching remaining roles via smart file matcher...")
        fuzzy_map = match_files_by_fuzzy(folder_path)
        for r, fpath in fuzzy_map.items():
            if r not in role_file_map:
                role_file_map[r] = fpath
                
    log(f"  Matched {len(role_file_map)} / 14 roles.")
    if 'pointer' not in role_file_map:
        log("  ❌ Error: Could not find main 'pointer/arrow' cursor file. Skipping.")
        return False
        
    # 1. Copy raw cursor files to D:\Mouse Cursors\Cursors
    target_cursor_folder = os.path.join(CURSORS_TARGET_DIR, clean_theme_id)
    os.makedirs(target_cursor_folder, exist_ok=True)
    for root, dirs, files in os.walk(folder_path):
        dirs[:] = [d for d in dirs if d != "__MACOSX"]
        for f in files:
            src = os.path.join(root, f)
            rel = os.path.relpath(src, folder_path)
            dst = os.path.join(target_cursor_folder, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            try:
                shutil.copy2(src, dst)
            except Exception:
                pass

    # If the source pack lacked an .inf file, generate install.inf so static/registry mode also works
    if not inf_path:
        inf_key_map = {
            'pointer': 'pointer',
            'link': 'link',
            'text': 'text',
            'busy': 'busy',
            'work': 'working',
            'cross': 'precision',
            'alternate': 'alternate',
            'dgn1': 'dgn1',
            'dgn2': 'dgn2',
            'horz': 'horz',
            'vert': 'vert',
            'move': 'move',
            'unavail': 'unavailable',
            'help': 'help',
        }
        gen_inf_path = os.path.join(target_cursor_folder, "install.inf")
        if not os.path.exists(gen_inf_path):
            inf_lines = [
                "[Version]",
                "signature=\"$CHICAGO$\"",
                "",
                "[DefaultInstall]",
                "",
                "[Strings]",
                f"SCHEME_NAME = \"{clean_theme_id}\""
            ]
            folder_abs = os.path.abspath(folder_path)
            for _, role in STANDARD_14_ROLES:
                src_f = role_file_map.get(role)
                if src_f:
                    src_abs = os.path.abspath(src_f)
                    if src_abs.startswith(folder_abs + os.sep):
                        rel_cur = os.path.relpath(src_abs, folder_abs)
                        inf_lines.append(f"{inf_key_map[role]} = \"{rel_cur}\"")
            with open(gen_inf_path, "w", encoding="utf-8") as inf_f:
                inf_f.write("\n".join(inf_lines) + "\n")
            log(f"  Generated install.inf for static registry support ({len(inf_lines) - 7} roles).")
                
    # 2. Generate DynamicCursor 64x64 Spritesheets & Hotspots
    target_dyn_dir = os.path.join(FLX_THEMES_DIR, clean_theme_id)
    os.makedirs(target_dyn_dir, exist_ok=True)
    
    hotspots = {}
    animations = {}
    for png_name, role in STANDARD_14_ROLES:
        src_file = role_file_map.get(role)
        if not src_file or not os.path.exists(src_file):
            src_file = role_file_map.get('pointer')
            if not src_file or not os.path.exists(src_file):
                src_file = DEFAULT_WINDOWS_CURSORS.get(role, DEFAULT_WINDOWS_CURSORS['pointer'])
                
        out_png = os.path.join(target_dyn_dir, png_name)
        ok, hx, hy, delay, frames = convert_cursor_to_spritesheet(src_file, out_png, target_size=64)
        if ok:
            hx, hy = get_hotspot_for_role(clean_theme_id, role, hx, hy, out_png)
            hotspots[role] = (hx, hy)
            animations[role] = (delay, frames)
        else:
            hotspots[role] = (32, 32)
            animations[role] = (83, 1)
            
    # 3. Write theme.ini in exact DynamicCursor format
    ini_path = os.path.join(target_dyn_dir, "theme.ini")
    with open(ini_path, "w", encoding="utf-8") as f:
        f.write("[Hotspots]\n")
        for role, (hx, hy) in hotspots.items():
            f.write(f"{role}X={hx}\n")
            f.write(f"{role}Y={hy}\n")
        f.write("\n[Animation]\n")
        for role, (delay, frames) in animations.items():
            f.write(f"{role}_delay={delay}\n")
            f.write(f"{role}_frames={frames}\n")
            
    log(f"  Generated 14 spritesheets and theme.ini in: {target_dyn_dir}")
    
    # 4. Generate 48x48 Preview Thumbnail for GUI
    pointer_png = os.path.join(target_dyn_dir, "pointer.png")
    clean_prev_base = re.sub(r'[^a-zA-Z0-9_-]', '_', clean_theme_id.lower())
    prev_name = f"{clean_prev_base}.png"
    if os.path.exists(pointer_png):
        try:
            with Image.open(pointer_png) as im:
                first_frame = im.crop((0, 0, 64, 64))
                thumb = Image.new("RGBA", (48, 48), (0, 0, 0, 0))
                first_frame.thumbnail((48, 48), Image.Resampling.LANCZOS)
                offset_x = (48 - first_frame.size[0]) // 2
                offset_y = (48 - first_frame.size[1]) // 2
                thumb.paste(first_frame, (offset_x, offset_y), first_frame)
                os.makedirs(FLX_PREVIEWS_DIR, exist_ok=True)
                thumb.save(os.path.join(FLX_PREVIEWS_DIR, prev_name))
                log(f"  Generated thumbnail preview: {prev_name}")
        except Exception as e:
            log(f"  Preview generation note: {e}")
            prev_name = "default.png"
    else:
        prev_name = "default.png"
        
    # 5. Register in CursorSwitcher.ini under [InstalledThemes]
    flx_ini = r"C:\Users\KorosSama\Documents\GitHub\FlxAHK\Scripts\CursorSwitcher.ini"
    disp_name = clean_theme_id.replace('_', ' ').replace('-', ' ').title()
    
    if os.path.exists(flx_ini):
        try:
            with open(flx_ini, "r", encoding="utf-8-sig") as f:
                raw_lines = [ln.replace("\ufeff", "") for ln in f.readlines()]

            has_section = any(l.strip().lower() == "[installedthemes]" for l in raw_lines)
            theme_exists = any(l.strip().lower().startswith(f"{clean_theme_id.lower()}=") for l in raw_lines)

            if not theme_exists:
                if raw_lines and not raw_lines[-1].endswith(("\n", "\r")):
                    raw_lines[-1] += "\n"
                if not has_section:
                    raw_lines.append("\n[InstalledThemes]\n")
                raw_lines.append(f"{clean_theme_id}={category}|{disp_name}|{prev_name}\n")
                tmp_ini = flx_ini + ".tmp"
                with open(tmp_ini, "w", encoding="utf-8", newline="") as f:
                    f.writelines(raw_lines)
                os.replace(tmp_ini, flx_ini)
                log(f"  Registered in CursorSwitcher.ini as [{category}] '{disp_name}'")
        except Exception as e:
            log(f"  Error writing to CursorSwitcher.ini: {e}")

    log(f"✅ Theme '{clean_theme_id}' successfully installed!")
    return True

def safe_move_item(src_path, dst_dir, item_name):
    os.makedirs(dst_dir, exist_ok=True)
    dst_path = os.path.join(dst_dir, item_name)
    if os.path.exists(dst_path):
        stem, ext = os.path.splitext(item_name) if not os.path.isdir(src_path) else (item_name, "")
        dst_path = os.path.join(dst_dir, f"{stem}_{int(time.time())}{ext}")
    try:
        shutil.move(src_path, dst_path)
    except Exception as e:
        log(f"  Warning: could not move '{item_name}' to '{dst_dir}': {e}")

def process_single_item(full_path, item_name, category):
    if item_name.startswith("_") or item_name.lower() in ("installed", "_failed", "desktop.ini"):
        return "ignored"

    extract_temp = os.path.join(AUTO_INSTALL_DIR, "_temp_extract")
    failed_dir = os.path.join(AUTO_INSTALL_DIR, "_Failed")
    installed = False

    if item_name.lower().endswith(('.zip', '.rar', '.7z')):
        log(f"\nProcessing archive: {item_name} [{category}]")
        if os.path.exists(extract_temp):
            shutil.rmtree(extract_temp, ignore_errors=True)

        if extract_archive(full_path, extract_temp):
            theme_name = os.path.splitext(item_name)[0]
            clean_name = re.sub(r'^\[(Anime|Safe)\]\s*', '', theme_name, flags=re.IGNORECASE)

            subdirs = [
                os.path.join(extract_temp, d)
                for d in os.listdir(extract_temp)
                if os.path.isdir(os.path.join(extract_temp, d)) and d != "__MACOSX" and not d.startswith(".")
            ]
            target_dir = subdirs[0] if len(subdirs) == 1 else extract_temp

            if install_theme_from_folder(target_dir, clean_name, category):
                installed = True
        shutil.rmtree(extract_temp, ignore_errors=True)
        safe_move_item(full_path, INSTALLED_ARCHIVE_DIR if installed else failed_dir, item_name)
        return "installed" if installed else "failed"

    if os.path.isdir(full_path):
        log(f"\nProcessing folder: {item_name} [{category}]")
        clean_name = re.sub(r'^\[(Anime|Safe)\]\s*', '', item_name, flags=re.IGNORECASE)
        if install_theme_from_folder(full_path, clean_name, category):
            installed = True
        safe_move_item(full_path, INSTALLED_ARCHIVE_DIR if installed else failed_dir, item_name)
        return "installed" if installed else "failed"

    return "ignored"

def process_autoinstall_queue():
    os.makedirs(AUTO_INSTALL_DIR, exist_ok=True)
    os.makedirs(INSTALLED_ARCHIVE_DIR, exist_ok=True)
    safe_dir = os.path.join(AUTO_INSTALL_DIR, "Safe")
    anime_dir = os.path.join(AUTO_INSTALL_DIR, "Anime")
    os.makedirs(safe_dir, exist_ok=True)
    os.makedirs(anime_dir, exist_ok=True)

    total_installed = 0
    total_failed = 0

    for cat, sub_dir in [("Safe", safe_dir), ("Anime", anime_dir)]:
        if os.path.exists(sub_dir):
            for item in os.listdir(sub_dir):
                p = os.path.join(sub_dir, item)
                status = process_single_item(p, item, cat)
                if status == "installed":
                    total_installed += 1
                elif status == "failed":
                    total_failed += 1

    for item in os.listdir(AUTO_INSTALL_DIR):
        p = os.path.join(AUTO_INSTALL_DIR, item)
        if p in [INSTALLED_ARCHIVE_DIR, safe_dir, anime_dir]:
            continue
        if item.startswith("_") or item.lower().endswith((".txt", ".log", ".md", ".ini")):
            continue

        lower = item.lower()
        if "[safe]" in lower or any(w in lower for w in ['minimal', 'point', 'dim', 'aero', 'clean', 'simple', 'nordic', 'windows']):
            cat = "Safe"
        else:
            cat = "Anime"

        status = process_single_item(p, item, cat)
        if status == "installed":
            total_installed += 1
        elif status == "failed":
            total_failed += 1

    return total_installed, total_failed

if __name__ == '__main__':
    log("Auto-Installer runner started...")
    installed_count, failed_count = process_autoinstall_queue()
    log(f"Auto-Installer completed. Installed={installed_count}, Failed={failed_count}.\n")
    print(f"SUCCESS:{installed_count}")
    print(f"FAILED:{failed_count}")
    if failed_count > 0 and installed_count == 0:
        sys.exit(1)
