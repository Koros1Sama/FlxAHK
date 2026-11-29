import os
import glob
import struct
import io
from PIL import Image

ROLE_MAP = [
    ('pointer',   32512, ['pointer', 'normal', 'arrow']),
    ('link',      32649, ['link', 'hand']),
    ('text',      32513, ['text', 'beam']),
    ('busy',      32514, ['busy', 'wait']),
    ('work',      32650, ['working', 'work', 'appstarting']),
    ('cross',     32515, ['precision', 'cross']),
    ('alternate', 32516, ['alternate', 'uparrow', 'up']),
    ('dgn1',      32642, ['dgn1', 'sizenwse', 'diagonal_resize1', 'nwse', 'diares1']),
    ('dgn2',      32643, ['dgn2', 'sizenesw', 'diagonal_resize2', 'nesw', 'diares2']),
    ('horz',      32644, ['horz', 'sizewe', 'horizontal_resize', 'we', 'horires']),
    ('vert',      32645, ['vert', 'sizens', 'vertical_resize', 'ns', 'vertres']),
    ('move',      32646, ['move', 'sizeall']),
    ('unavail',   32648, ['unavailable', 'unavailiable', 'no']),
    ('help',      32651, ['help'])
]

DEFAULT_WINDOWS_CURSORS = {
    'pointer':   r'C:\Windows\Cursors\aero_arrow.cur',
    'link':      r'C:\Windows\Cursors\aero_link.cur',
    'text':      r'C:\Windows\Cursors\beam_r.cur',
    'busy':      r'C:\Windows\Cursors\aero_busy.ani',
    'work':      r'C:\Windows\Cursors\aero_working.ani',
    'cross':     r'C:\Windows\Cursors\cross_r.cur',
    'alternate': r'C:\Windows\Cursors\aero_up.cur',
    'dgn1':      r'C:\Windows\Cursors\aero_nwse.cur',
    'dgn2':      r'C:\Windows\Cursors\aero_nesw.cur',
    'horz':      r'C:\Windows\Cursors\aero_ew.cur',
    'vert':      r'C:\Windows\Cursors\aero_ns.cur',
    'move':      r'C:\Windows\Cursors\aero_move.cur',
    'unavail':   r'C:\Windows\Cursors\aero_unavail.cur',
    'help':      r'C:\Windows\Cursors\aero_helpsel.cur'
}

def parse_inf_strings(inf_path):
    strings = {}
    with open(inf_path, 'r', encoding='latin1') as f:
        in_strings = False
        for line in f:
            line = line.strip()
            if not line or line.startswith(';'):
                continue
            if line.lower() == '[strings]':
                in_strings = True
                continue
            if in_strings and line.startswith('['):
                break
            if in_strings and '=' in line:
                k, v = line.split('=', 1)
                strings[k.strip().lower()] = v.strip().strip('"')
    return strings

def parse_ani_frames_and_info(ani_path):
    with open(ani_path, 'rb') as f:
        data = f.read()
    if data[:4] != b'RIFF' or data[8:12] != b'ACON':
        return [], 83, 0, 0
    frames = []
    jif_rate = 5
    idx = 12
    while idx < len(data) - 8:
        tag = data[idx:idx+4]
        size = struct.unpack('<I', data[idx+4:idx+8])[0]
        payload = data[idx+8:idx+8+size]
        if tag == b'anih':
            cbSize, nFrames, nSteps, cx, cy, cBitCount, cPlanes, jif_rate, flags = struct.unpack('<9I', payload[:36])
        elif tag == b'LIST' and payload[:4] == b'fram':
            sub_idx = 4
            while sub_idx < len(payload) - 8:
                sub_tag = payload[sub_idx:sub_idx+4]
                sub_size = struct.unpack('<I', payload[sub_idx+4:sub_idx+8])[0]
                if sub_tag == b'icon':
                    frames.append(payload[sub_idx+8:sub_idx+8+sub_size])
                sub_idx += 8 + sub_size + (sub_size % 2)
        idx += 8 + size + (size % 2)
    
    hs_x, hs_y = 0, 0
    if frames and len(frames[0]) >= 14:
        idReserved, idType, idCount = struct.unpack('<3H', frames[0][:6])
        if idType == 2 and idCount > 0:
            bWidth, bHeight, bColors, bReserved, hs_x, hs_y = struct.unpack('<4B2H', frames[0][6:14])
    
    delay_ms = int(jif_rate * 16.666)
    if delay_ms < 16:
        delay_ms = 83
    return frames, delay_ms, hs_x, hs_y

def decode_single_cur(payload):
    if len(payload) < 22:
        try:
            return Image.open(io.BytesIO(payload)).convert('RGBA'), 0, 0
        except Exception:
            return Image.new('RGBA', (32, 32), (0, 0, 0, 0)), 0, 0
    
    idReserved, idType, idCount = struct.unpack('<3H', payload[:6])
    if idCount < 1:
        try:
            return Image.open(io.BytesIO(payload)).convert('RGBA'), 0, 0
        except Exception:
            return Image.new('RGBA', (32, 32), (0, 0, 0, 0)), 0, 0
    
    best_area = -1
    best_entry = None
    
    for i in range(idCount):
        entry = payload[6 + i * 16 : 22 + i * 16]
        bW, bH, bColors, bReserved, hs_x, hs_y, dwBytes, dwOffset = struct.unpack('<4B2H2I', entry)
        w = bW if bW > 0 else 256
        h = bH if bH > 0 else 256
        area = w * h
        if area > best_area:
            best_area = area
            best_entry = (w, h, bColors, bReserved, hs_x, hs_y, dwBytes, dwOffset)
    
    if not best_entry:
        return Image.new('RGBA', (32, 32), (0, 0, 0, 0)), 0, 0
        
    w, h, bColors, bReserved, hs_x, hs_y, dwBytes, dwOffset = best_entry
    dib = payload[dwOffset : dwOffset + dwBytes]
    
    # Check if PNG compressed (Vista+)
    if dib[:8] == b'\x89PNG\r\n\x1a\n':
        try:
            im = Image.open(io.BytesIO(dib)).convert('RGBA')
            return im, hs_x, hs_y
        except Exception:
            pass
        
    single_cur = (
        struct.pack('<3H', 0, idType if idType in (1, 2) else 2, 1) +
        struct.pack('<4B2H2I', w if w < 256 else 0, h if h < 256 else 0, bColors, bReserved, hs_x, hs_y, dwBytes, 22) +
        dib
    )
    
    try:
        im = Image.open(io.BytesIO(single_cur)).convert('RGBA')
    except Exception:
        im = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    
    # If it already has transparent pixels, we are good!
    extrema = im.getextrema()
    if extrema and len(extrema) >= 4 and extrema[3][0] < 255:
        return im, hs_x, hs_y
    
    # Otherwise apply 1-bit AND mask from DIB
    if len(dib) >= 40:
        biSize, biWidth, biHeight, biPlanes, biBitCount = struct.unpack('<3I2H', dib[:16])
        actual_h = biHeight // 2
        if actual_h <= 0:
            actual_h = biHeight
        
        biClrUsed = struct.unpack('<I', dib[32:36])[0]
        num_colors = biClrUsed if biClrUsed > 0 else (1 << biBitCount if biBitCount <= 8 else 0)
        palette_size = num_colors * 4
        xor_row_size = ((biWidth * biBitCount + 31) // 32) * 4
        xor_size = xor_row_size * actual_h
        and_offset = 40 + palette_size + xor_size
        and_row_size = ((biWidth + 31) // 32) * 4
        and_size = and_row_size * actual_h
        
        if len(dib) >= and_offset + and_size and biWidth == im.size[0] and actual_h == im.size[1]:
            and_mask = dib[and_offset : and_offset + and_size]
            raw_rgba = bytearray(im.tobytes())
            for y in range(actual_h):
                dib_y = (actual_h - 1) - y
                row_mask_offset = dib_y * and_row_size
                for x in range(biWidth):
                    idx = (y * biWidth + x) * 4
                    mask_byte = and_mask[row_mask_offset + (x >> 3)]
                    mask_bit = (mask_byte >> (7 - (x & 7))) & 1
                    if mask_bit == 1:
                        raw_rgba[idx + 3] = 0
                    else:
                        raw_rgba[idx + 3] = 255
            im = Image.frombytes('RGBA', (biWidth, actual_h), bytes(raw_rgba))
            
    return im, hs_x, hs_y

def convert_cursor_to_spritesheet(src_path, out_png, target_size=64):
    if not os.path.exists(src_path):
        return False, 0, 0, 83, 1
    
    if src_path.lower().endswith('.ani'):
        frames, delay_ms, ani_hs_x, ani_hs_y = parse_ani_frames_and_info(src_path)
        if frames:
            pil_frames = []
            frame_hs_x = 0
            frame_hs_y = 0
            for idx_fr, fr in enumerate(frames):
                try:
                    im, cur_hx, cur_hy = decode_single_cur(fr)
                    pil_frames.append(im)
                    if idx_fr == 0:
                        frame_hs_x = cur_hx
                        frame_hs_y = cur_hy
                except Exception:
                    pass
            if pil_frames:
                orig_w, orig_h = pil_frames[0].size
                eff_hx = frame_hs_x if (frame_hs_x != 0 or frame_hs_y != 0) else ani_hs_x
                eff_hy = frame_hs_y if (frame_hs_x != 0 or frame_hs_y != 0) else ani_hs_y
                scale_x = target_size / (orig_w if orig_w > 0 else target_size)
                scale_y = target_size / (orig_h if orig_h > 0 else target_size)
                scaled_hs_x = int(round(eff_hx * scale_x))
                scaled_hs_y = int(round(eff_hy * scale_y))
                sheet = Image.new('RGBA', (target_size * len(pil_frames), target_size), (0, 0, 0, 0))
                for i, fr in enumerate(pil_frames):
                    fr_scaled = fr.resize((target_size, target_size), Image.Resampling.LANCZOS)
                    sheet.paste(fr_scaled, (i * target_size, 0))
                sheet.save(out_png)
                return True, scaled_hs_x, scaled_hs_y, delay_ms, len(pil_frames)

    # Static .cur or fallback
    try:
        with open(src_path, 'rb') as f:
            data = f.read()
        
        im, orig_hs_x, orig_hs_y = decode_single_cur(data)
        orig_w, orig_h = im.size
        scale_x = target_size / (orig_w if orig_w > 0 else target_size)
        scale_y = target_size / (orig_h if orig_h > 0 else target_size)
        scaled_hs_x = int(round(orig_hs_x * scale_x))
        scaled_hs_y = int(round(orig_hs_y * scale_y))
        im_scaled = im.resize((target_size, target_size), Image.Resampling.LANCZOS)
        im_scaled.save(out_png)
        return True, scaled_hs_x, scaled_hs_y, 0, 1
    except Exception as e:
        print(f"Error converting static cursor {src_path}: {e}")
        return False, 0, 0, 83, 1

def get_theme_files(theme_id, cursors_base_dir):
    files = {}
    if theme_id in ['Default', 'Windows Default', '']:
        return DEFAULT_WINDOWS_CURSORS
    
    theme_dir = os.path.join(cursors_base_dir, theme_id)
    if not os.path.exists(theme_dir):
        return {}
    
    infs = (glob.glob(os.path.join(theme_dir, '*.inf')) + 
            glob.glob(os.path.join(theme_dir, '.*.inf')) + 
            glob.glob(os.path.join(theme_dir, '**', '*.inf'), recursive=True))
    if not infs:
        return {}
    
    # If multiple inf files, prefer Windows version
    inf_path = infs[0]
    for i in infs:
        if 'windows' in i.lower():
            inf_path = i
            break
            
    inf_dir = os.path.dirname(inf_path)
    strings = parse_inf_strings(inf_path)
    
    for role_name, _ocr, keys in ROLE_MAP:
        cur_file = None
        for k in keys:
            if k in strings and strings[k]:
                candidate = os.path.join(inf_dir, strings[k])
                if os.path.exists(candidate):
                    cur_file = candidate
                    break
        if not cur_file:
            for f in os.listdir(inf_dir):
                fl = f.lower()
                for k in keys:
                    if k in fl and (fl.endswith('.cur') or fl.endswith('.ani')):
                        cur_file = os.path.join(inf_dir, f)
                        break
                if cur_file:
                    break
        
        if cur_file and os.path.exists(cur_file):
            files[role_name] = cur_file
        else:
            files[role_name] = DEFAULT_WINDOWS_CURSORS.get(role_name)
    
    return files

def get_hotspot_for_role(folder_name, role_name, hx, hy, png_path=None):
    # Known author oversights / unassigned hotspots
    if folder_name == 'ellen-joe':
        special = {
            'pointer': (0, 0),
            'link': (10, 0),
            'text': (8, 18),
            'busy': (32, 32),
            'work': (0, 0),
            'cross': (15, 15),
            'alternate': (8, 0),
            'dgn1': (15, 15),
            'dgn2': (15, 15),
            'horz': (15, 15),
            'vert': (15, 15),
            'move': (15, 15),
            'unavail': (0, 0),
            'help': (0, 0)
        }
        return special.get(role_name, (hx, hy))

    if folder_name == 'DIM Violet' and role_name == 'move' and hx == 0 and hy == 0:
        return (2, 4)

    centered_val = (30, 30) if folder_name in ('kurumi-tokisaki', 'furina-genshin-impact', 'arlecchino') else (32, 32)
    centered_roles = ('busy', 'cross', 'move', 'dgn1', 'dgn2', 'horz', 'vert', 'unavail')

    if hx == 0 and hy == 0 and role_name in ('busy', 'cross', 'move'):
        return centered_val

    # Smart safeguard: if author set an edge/corner hotspot (<16, <20) on a centered graphic whose 8x8 corner is empty
    if png_path and os.path.exists(png_path) and role_name in centered_roles and (hx < 16 and hy < 20):
        try:
            with Image.open(png_path) as im:
                frame0 = im.crop((0, 0, min(64, im.width), min(64, im.height))).convert('RGBA')
                corner_alpha = frame0.crop((0, 0, 8, 8)).getchannel('A').getextrema()[1]
                bbox = frame0.getchannel('A').getbbox()
                if corner_alpha == 0 and bbox:
                    bw = bbox[2] - bbox[0]
                    bh = bbox[3] - bbox[1]
                    mid_x = (bbox[0] + bbox[2]) / 2.0
                    mid_y = (bbox[1] + bbox[3]) / 2.0
                    if (bw >= 20 or bh >= 20) and abs(mid_x - 32.0) <= 6.0 and abs(mid_y - 32.0) <= 6.0:
                        return centered_val
        except Exception:
            pass

    return (hx, hy)

def generate_all():
    cursors_base_dir = r"D:\Mouse Cursors\Cursors"
    dyn_themes_dir = r"D:\Projects\Desktop\FlxAHK\Scripts\DynamicCursor\themes"
    os.makedirs(dyn_themes_dir, exist_ok=True)

    all_themes = [
        ("Default", "Default"),
        ("Point.er Pack\\Point.er White", "Point.er White"),
        ("Point.er Pack\\Point.er Black", "Point.er Black"),
        ("DIM v4 - InfraRed", "DIM InfraRed"),
        ("DIM Violet", "DIM Violet"),
        ("ellen-joe", "ellen-joe"),
        ("ellen-joe-chibi", "ellen-joe-chibi"),
        ("ellen-joe-pixel", "ellen-joe-pixel"),
        ("kurumi-tokisaki", "kurumi-tokisaki"),
        ("furina-genshin-impact", "furina-genshin-impact"),
        ("arlecchino", "arlecchino"),
        ("Hollow Knight - Hornet Cursor", "hornet")
    ]

    for theme_id, folder_name in all_themes:
        target_dir = os.path.join(dyn_themes_dir, folder_name)
        os.makedirs(target_dir, exist_ok=True)
        print("\n==========================================")
        print(f"Generating theme: {folder_name} (ID: {theme_id})")
        files = get_theme_files(theme_id, cursors_base_dir)
        
        hotspots = {}
        animations = {}
        for role_name, _ocr, _ in ROLE_MAP:
            src_cur = files.get(role_name)
            out_png = os.path.join(target_dir, f"{role_name}.png")
            if not src_cur or not os.path.exists(src_cur):
                src_cur = DEFAULT_WINDOWS_CURSORS[role_name]
            
            ok, hx, hy, delay, frames = convert_cursor_to_spritesheet(src_cur, out_png, target_size=64)
            if ok:
                hx, hy = get_hotspot_for_role(folder_name, role_name, hx, hy, out_png)
                hotspots[role_name] = (hx, hy)
                animations[role_name] = (delay, frames)
                print(f"  [{folder_name}] {role_name:10}: {frames} frame(s), delay={delay}ms, hotspot=({hx}, {hy})")
            else:
                print(f"  [FAIL] {role_name}: {src_cur}")
        
        ini_path = os.path.join(target_dir, "theme.ini")
        with open(ini_path, "w", encoding="utf-8") as f:
            f.write("[Hotspots]\n")
            for role_name, (hx, hy) in hotspots.items():
                f.write(f"{role_name}X={hx}\n")
                f.write(f"{role_name}Y={hy}\n")
            f.write("\n[Animation]\n")
            for role_name, (delay, frames) in animations.items():
                f.write(f"{role_name}_delay={delay}\n")
                f.write(f"{role_name}_frames={frames}\n")

    print("\nAll 12 themes generated successfully!")

    # Sync active theme into DynamicCursor config directory
    try:
        import configparser
        import shutil
        scripts_dir = os.path.dirname(os.path.dirname(dyn_themes_dir))
        cs_ini = os.path.join(scripts_dir, "CursorSwitcher.ini")
        if os.path.exists(cs_ini):
            cp = configparser.ConfigParser()
            cp.read(cs_ini, encoding="utf-8-sig")
            curr_mode = cp.get("Settings", "CurrentMode", fallback="Safe").strip()
            theme_key = "AnimeTheme" if curr_mode.lower() == "anime" else "SafeTheme"
            active_theme = cp.get("Settings", theme_key, fallback="DIM v4 - InfraRed").strip()
            folder_map = {
                "Point.er White": "Point.er White",
                "Point.er Black": "Point.er Black",
                "DIM v4 - InfraRed": "DIM InfraRed",
                "DIM Violet": "DIM Violet",
                "ellen-joe-chibi": "ellen-joe-chibi",
                "ellen-joe-pixel": "ellen-joe-pixel",
                "ellen-joe": "ellen-joe",
                "kurumi-tokisaki": "kurumi-tokisaki",
                "furina-genshin-impact": "furina-genshin-impact",
                "arlecchino": "arlecchino",
                "Hollow Knight - Hornet Cursor": "hornet",
                "Default": "Default"
            }
            mapped_folder = folder_map.get(active_theme)
            if not mapped_folder:
                for k, v in folder_map.items():
                    if k.lower() in active_theme.lower():
                        mapped_folder = v
                        break
            if mapped_folder:
                src_folder = os.path.join(dyn_themes_dir, mapped_folder)
                cfg_folder = os.path.join(os.path.dirname(dyn_themes_dir), "config")
                if os.path.exists(src_folder) and os.path.exists(cfg_folder):
                    for png_file in glob.glob(os.path.join(src_folder, "*.png")):
                        shutil.copy2(png_file, cfg_folder)
                    src_ini = os.path.join(src_folder, "theme.ini")
                    if os.path.exists(src_ini):
                        shutil.copy2(src_ini, os.path.join(cfg_folder, "theme.ini"))
                    print(f"Synced active theme '{mapped_folder}' into config directory: {cfg_folder}")
    except Exception as e:
        print("Note: Could not sync active theme config:", e)

def _resolve_pack_files_smart(source_dir):
    files = {}
    infs = (glob.glob(os.path.join(source_dir, '*.inf')) +
            glob.glob(os.path.join(source_dir, '.*.inf')) +
            glob.glob(os.path.join(source_dir, '**', '*.inf'), recursive=True))
    inf_dir = source_dir
    strings = {}
    if infs:
        inf_path = infs[0]
        for i in infs:
            if 'windows' in i.lower():
                inf_path = i
                break
        inf_dir = os.path.dirname(inf_path)
        strings = parse_inf_strings(inf_path)

    all_cur_files = []
    for root, _dirs, fnames in os.walk(inf_dir):
        for fn in fnames:
            fl = fn.lower()
            if fl.endswith('.cur') or fl.endswith('.ani') or fl.endswith('.png'):
                all_cur_files.append((fl, os.path.join(root, fn)))

    extra_aliases = {
        'link': ['hand', 'select', 'finger', 'link'],
        'pointer': ['arrow', 'normal', 'pointer', 'default', 'main'],
        'text': ['beam', 'ibeam', 'text'],
        'busy': ['busy', 'wait', 'loading', 'spin'],
        'work': ['work', 'working', 'appstart', 'background'],
        'alternate': ['alt', 'up', 'uparrow', 'alternate'],
        'dgn1': ['nwse', 'dgn1', 'diag1', 'diagonal1'],
        'dgn2': ['nesw', 'dgn2', 'diag2', 'diagonal2'],
        'horz': ['horz', 'ew', 'sizewe', 'horiz'],
        'vert': ['vert', 'ns', 'sizens'],
        'move': ['move', 'all', 'sizeall'],
        'unavail': ['unavail', 'no', 'block', 'deny', 'forbidden'],
    }

    for role_name, _ocr, keys in ROLE_MAP:
        cur_file = None
        for k in keys:
            if k in strings and strings[k]:
                cand = os.path.join(inf_dir, strings[k])
                if os.path.exists(cand):
                    cur_file = cand
                    break
        if not cur_file:
            search_keys = keys + extra_aliases.get(role_name, [])
            for fl, fpath in all_cur_files:
                base = os.path.splitext(fl)[0]
                if any(k in base for k in search_keys):
                    cur_file = fpath
                    break
        if cur_file and os.path.exists(cur_file):
            files[role_name] = cur_file
        else:
            files[role_name] = DEFAULT_WINDOWS_CURSORS.get(role_name)
    return files

def import_single_pack(source_path, pack_id, dyn_folder=None, preview_name=None):
    import shutil
    import zipfile
    import re

    cursors_base_dir = r"D:\Mouse Cursors\Cursors"
    dyn_themes_dir = r"D:\Projects\Desktop\FlxAHK\Scripts\DynamicCursor\themes"
    previews_dir = r"D:\Projects\Desktop\FlxAHK\Scripts\cursor_previews"
    os.makedirs(cursors_base_dir, exist_ok=True)
    os.makedirs(dyn_themes_dir, exist_ok=True)
    os.makedirs(previews_dir, exist_ok=True)

    safe_slug = re.sub(r'[^a-zA-Z0-9._-]+', '-', (dyn_folder or pack_id).strip()).strip('-') or 'custom-cursor'
    if not preview_name:
        preview_name = f"custom_{safe_slug}.png"

    pack_dir = os.path.join(cursors_base_dir, pack_id)
    src_norm = os.path.abspath(source_path)
    if os.path.isfile(src_norm) and src_norm.lower().endswith('.zip'):
        os.makedirs(pack_dir, exist_ok=True)
        with zipfile.ZipFile(src_norm, 'r') as zf:
            zf.extractall(pack_dir)
        work_dir = pack_dir
    elif os.path.isdir(src_norm):
        if os.path.commonpath([src_norm, os.path.abspath(cursors_base_dir)]) != os.path.abspath(cursors_base_dir):
            if os.path.exists(pack_dir):
                shutil.rmtree(pack_dir, ignore_errors=True)
            shutil.copytree(src_norm, pack_dir, dirs_exist_ok=True)
            work_dir = pack_dir
        else:
            work_dir = src_norm
    else:
        raise FileNotFoundError(f"Source pack not found: {source_path}")

    files = _resolve_pack_files_smart(work_dir)
    target_dir = os.path.join(dyn_themes_dir, safe_slug)
    os.makedirs(target_dir, exist_ok=True)

    hotspots = {}
    animations = {}
    for role_name, _ocr, _ in ROLE_MAP:
        src_cur = files.get(role_name) or DEFAULT_WINDOWS_CURSORS[role_name]
        out_png = os.path.join(target_dir, f"{role_name}.png")
        if src_cur.lower().endswith('.png'):
            with Image.open(src_cur).convert('RGBA') as im:
                fr = im.crop((0, 0, min(im.width, im.height), min(im.width, im.height))).resize((64, 64), Image.Resampling.LANCZOS)
                fr.save(out_png)
            hx, hy, delay, frames = 0, 0, 83, 1
            ok = True
        else:
            ok, hx, hy, delay, frames = convert_cursor_to_spritesheet(src_cur, out_png, target_size=64)
        if ok:
            hx, hy = get_hotspot_for_role(safe_slug, role_name, hx, hy, out_png)
            hotspots[role_name] = (hx, hy)
            animations[role_name] = (delay, frames)

    ini_path = os.path.join(target_dir, "theme.ini")
    with open(ini_path, "w", encoding="utf-8") as f:
        f.write("[Hotspots]\n")
        for role_name, (hx, hy) in hotspots.items():
            f.write(f"{role_name}X={hx}\n")
            f.write(f"{role_name}Y={hy}\n")
        f.write("\n[Animation]\n")
        for role_name, (delay, frames) in animations.items():
            f.write(f"{role_name}_delay={delay}\n")
            f.write(f"{role_name}_frames={frames}\n")

    ptr_png = os.path.join(target_dir, "pointer.png")
    prev_out = os.path.join(previews_dir, preview_name)
    if os.path.exists(ptr_png):
        with Image.open(ptr_png).convert('RGBA') as im:
            cell = min(im.width, im.height)
            fr0 = im.crop((0, 0, cell, cell)).resize((48, 48), Image.Resampling.LANCZOS)
            fr0.save(prev_out)

    print(f"IMPORT_OK|{pack_id}|{safe_slug}|{preview_name}")

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="DynamicCursor asset & hotspot generator")
    parser.add_argument("--import-pack", help="Source cursor pack directory or .zip archive")
    parser.add_argument("--id", help="Theme identifier / folder name under Cursors\\")
    parser.add_argument("--dyn-folder", help="Target folder slug under DynamicCursor\\themes\\")
    parser.add_argument("--preview", help="Preview filename inside cursor_previews\\")
    args, _unknown = parser.parse_known_args()
    if args.import_pack:
        pack_id = args.id or os.path.splitext(os.path.basename(os.path.abspath(args.import_pack)))[0]
        import_single_pack(args.import_pack, pack_id, args.dyn_folder, args.preview)
    else:
        generate_all()
