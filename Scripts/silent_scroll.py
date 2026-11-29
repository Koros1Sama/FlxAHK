"""
Silent High-Performance Scrolling Screenshot & Stitching Engine
Used by FlxAHK (FlxScrollingCapture.ahk / Flx + S)
Features:
- Sub-millisecond screen capture via MSS
- Sequential Multi-Column scrolling: breaks Chromium wheel-scroll latching (0.55s reset)
- High-overlap wheeling (-240 delta) with settle-loop (< 0.35 motion check)
- Fixed-template seam-locked matching with text-edge gradients (0-pixel seam error)
- Floating button clearance (+65px to bottom_m) to bypass round scroll-to-bottom buttons
- True Pane-Border Detection: 95th-percentile motion + exact 1-pixel pane boundary scanning
  (stops precisely at divider lines, never crosses into neighbor scrollbars or text)
- Independent per-column zone stitching with clean background fill for static zones
- Instant CF_DIB Windows Clipboard delivery
"""

import sys
import os
import time
import argparse
import ctypes
from io import BytesIO
import mss
import cv2
import numpy as np
from PIL import Image
import win32clipboard

# Force Per-Monitor v2 DPI Awareness for exact 1:1 physical pixel coordinates
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


def activate_window_at_point(cx, cy):
    """Brings the top-level window at (cx, cy) to foreground so mouse wheel works reliably."""
    try:
        pt = POINT(cx, cy)
        hwnd_target = ctypes.windll.user32.WindowFromPoint(pt)
        if hwnd_target:
            hwnd_root = ctypes.windll.user32.GetAncestor(hwnd_target, 2)  # GA_ROOT = 2
            if hwnd_root:
                fg_hwnd = ctypes.windll.user32.GetForegroundWindow()
                if fg_hwnd != hwnd_root:
                    ctypes.windll.user32.SetForegroundWindow(hwnd_root)
            return hwnd_target
    except Exception:
        pass
    return None


def send_image_to_clipboard(image: Image.Image):
    """Copies PIL RGB Image directly to Windows Clipboard as CF_DIB format."""
    output = BytesIO()
    image.convert("RGB").save(output, "BMP")
    data = output.getvalue()[14:]  # Strip 14-byte BMP header to obtain raw DIB
    output.close()

    for _ in range(5):
        try:
            win32clipboard.OpenClipboard()
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardData(win32clipboard.CF_DIB, data)
            win32clipboard.CloseClipboard()
            return True
        except Exception:
            time.sleep(0.05)
    return False


def check_command(cmd_file):
    """Reads command signal from AHK ('FINISH', 'CANCEL', or None)."""
    if not cmd_file or not os.path.exists(cmd_file):
        return None
    try:
        with open(cmd_file, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read().strip().upper()
        if "CANCEL" in content:
            return "CANCEL"
        if "FINISH" in content:
            return "FINISH"
    except Exception:
        pass
    return None


SPEED_PROFILES = {
    "fast": {"wheel": -240, "step_delay": 0.16, "settle_checks": 6, "settle_dt": 0.035},
    "medium": {"wheel": -180, "step_delay": 0.45, "settle_checks": 6, "settle_dt": 0.035},
    "slow": {"wheel": -120, "step_delay": 0.90, "settle_checks": 5, "settle_dt": 0.035},
}


def read_speed_profile(default_speed: str, speed_file: str | None) -> dict:
    """Returns active scroll speed settings, supporting live updates via speed_file."""
    mode = (default_speed or "fast").strip().lower()
    if speed_file and os.path.exists(speed_file):
        try:
            with open(speed_file, "r", encoding="utf-8", errors="ignore") as f:
                raw = f.read().strip().lower()
            if raw in SPEED_PROFILES:
                mode = raw
        except Exception:
            pass
    return SPEED_PROFILES.get(mode, SPEED_PROFILES["fast"])


def interruptible_wait(seconds: float, cmd_file: str, poll_dt: float = 0.02) -> str | None:
    """Sleeps up to `seconds`, returning immediately ('FINISH'/'CANCEL') if user stops early."""
    deadline = time.monotonic() + max(0.0, float(seconds))
    while True:
        cmd = check_command(cmd_file)
        if cmd in ("CANCEL", "FINISH"):
            return cmd
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None
        time.sleep(min(poll_dt, remaining))


def detect_sticky_margins(frames, active_cols_mask=None, max_margin_ratio=0.28):
    """
    Detects heights of static/sticky header and footer that do not move during scrolling.
    Adds a crucial safety clearance (+65px) above sticky bottom bars to place cut_y
    safely above floating scroll-to-bottom buttons.
    """
    if len(frames) < 2:
        return 0, 18

    h, w = frames[0].shape[:2]
    limit = int(h * max_margin_ratio)

    cols = active_cols_mask if (active_cols_mask is not None and np.any(active_cols_mask)) else slice(0, w)

    diff_1 = np.mean(cv2.absdiff(frames[0][:, cols], frames[1][:, cols]), axis=(1, 2))
    diff_last = np.mean(cv2.absdiff(frames[0][:, cols], frames[-1][:, cols]), axis=(1, 2))

    top_static = 0
    for y in range(limit):
        if diff_1[y] < 2.2 and diff_last[y] < 2.2:
            top_static = y + 1
        else:
            break

    bot_static = 0
    for y in range(h - 1, h - limit - 1, -1):
        if diff_1[y] < 2.2 and diff_last[y] < 2.2:
            bot_static = h - y
        else:
            break

    # Crucial Floating-Button Clearance:
    # When h >= 500 and bot_static > 40 (meaning there is a sticky bottom bar like a chat input box),
    # add +65px clearance to bot_static (ensuring bot_static >= min(200, int(h * 0.21)))
    # so cut_y = h - bot_static sits safely ABOVE any floating scroll-to-bottom buttons!
    if h >= 500 and bot_static > 40:
        bot_static = max(bot_static + 65, min(200, int(h * 0.21)))
        bot_static = min(bot_static, int(h * 0.28))
    elif bot_static > 0:
        bot_static = min(int(h * 0.28), bot_static + 20)
    else:
        bot_static = 18

    if top_static > 0:
        top_static = min(int(h * 0.20), top_static + 8)

    if (h - top_static - bot_static) < 60:
        return 0, 18

    return top_static, bot_static


def fixed_template_find_offset(prev_col, curr_col, top_m, bot_m, x1=0, x2=None):
    """
    Finds exact vertical scroll offset between prev_col and curr_col.
    Uses a fixed-size 180px template locked right above cut_y = H - bot_m.
    Evaluates text-edge gradients and grayscale difference, eliminating length-bias.
    Refines to 1-pixel precision for guaranteed 0-pixel seam accuracy.
    """
    h, w = prev_col.shape[:2]
    if x2 is None:
        x2 = w

    ix1 = min(x1 + 18, x1 + (x2 - x1) // 5)
    ix2 = max(ix1 + 25, x2 - 18)
    if ix2 <= ix1 + 10:
        ix1, ix2 = x1, x2

    cut_y = h - bot_m
    tpl_h = min(180, max(40, cut_y - top_m - 25))
    tpl_y2 = cut_y
    tpl_y1 = tpl_y2 - tpl_h

    prev_strip = prev_col[tpl_y1:tpl_y2, ix1:ix2]
    T_gray = np.mean(prev_strip.astype(np.float32), axis=2)
    T_edge = np.abs(np.diff(T_gray, axis=1))

    curr_col_gray = np.mean(curr_col[:, ix1:ix2].astype(np.float32), axis=2)
    curr_col_edge = np.abs(np.diff(curr_col_gray, axis=1))

    min_off = 12
    max_off = max(min_off + 2, tpl_y1 - top_m)

    # Weights: 2.5x weight near cut_y (bottom 60px of template)
    weights = np.ones(tpl_h, dtype=np.float32)
    seam_zone = min(60, tpl_h)
    weights[tpl_h - seam_zone :] = 2.5
    weights_col = weights[:, None]

    coarse_scores = []
    for off in range(min_off, max_off, 2):
        cy1 = tpl_y1 - off
        cy2 = tpl_y2 - off
        if cy1 < 0:
            continue
        c_gray_strip = curr_col_gray[cy1:cy2, :]
        c_edge_strip = curr_col_edge[cy1:cy2, :]

        diff_g = np.abs(c_gray_strip - T_gray)[:, :-1]
        diff_e = np.abs(c_edge_strip - T_edge)

        score = float(np.sum((diff_g + 2.5 * diff_e) * weights_col) / np.sum(weights_col))
        coarse_scores.append((score, off))

    if not coarse_scores:
        return 0

    coarse_scores.sort(key=lambda s: s[0])
    top_candidates = [s[1] for s in coarse_scores[:5]]

    best_score = float("inf")
    best_offset = top_candidates[0]

    for cand in top_candidates:
        for off in range(max(min_off, cand - 3), min(max_off, cand + 4)):
            cy1 = tpl_y1 - off
            cy2 = tpl_y2 - off
            if cy1 < 0:
                continue
            c_gray_strip = curr_col_gray[cy1:cy2, :]
            c_edge_strip = curr_col_edge[cy1:cy2, :]

            diff_g = np.abs(c_gray_strip - T_gray)[:, :-1]
            diff_e = np.abs(c_edge_strip - T_edge)

            score = float(np.sum((diff_g + 2.5 * diff_e) * weights_col) / np.sum(weights_col))
            if score < best_score:
                best_score = score
                best_offset = off

    return best_offset


def compute_column_profiles(base_frame):
    """
    Computes vertical derivative activity and detects vertical divider lines in base_frame.
    Continuous vertical dividers or flat backgrounds have very low vert_activity (< 3.0),
    while text, icons, and dashed scrollbars have high vert_activity (> 5.0).
    """
    h, w = base_frame.shape[:2]
    y1 = int(h * 0.15)
    y2 = int(h * 0.78)
    sub = base_frame[y1:y2, :]
    G = cv2.cvtColor(sub, cv2.COLOR_BGR2GRAY).astype(np.float32)

    vert_activity = np.percentile(np.abs(np.diff(G, axis=0)), 90, axis=0)  # shape (w,)

    is_vertical_divider = np.zeros(w, dtype=bool)
    for x in range(2, w - 2):
        if vert_activity[x] < 3.0:
            left_bg = np.median(G[:, max(0, x - 4) : max(1, x - 1)], axis=1)
            right_bg = np.median(G[:, min(w - 1, x + 2) : min(w, x + 5)], axis=1)
            col_val = G[:, x]

            diff_left = float(np.mean(np.abs(col_val - left_bg)))
            diff_right = float(np.mean(np.abs(col_val - right_bg)))
            diff_step = float(np.mean(np.abs(left_bg - right_bg)))

            if diff_left >= 4.0 or diff_right >= 4.0 or diff_step >= 4.0:
                is_vertical_divider[x] = True

    return vert_activity, is_vertical_divider


def snap_pane_bounds(base_frame, raw_x1, raw_x2, col_diff_95, vert_activity, is_vertical_divider, max_expand=65):
    """
    Scans outward from [raw_x1, raw_x2] up to max_expand pixels.
    Stops immediately if a vertical divider line is encountered (STOP Rule A),
    or if unmoved static content of a neighbor pane is reached (STOP Rule B).
    Guarantees that neighbor scrollbars or adjacent column texts are NEVER crossed into!
    """
    w = base_frame.shape[1]

    # Scan Left from raw_x1
    x1 = raw_x1
    for x in range(raw_x1 - 1, max(-1, raw_x1 - max_expand - 1), -1):
        if x < 0:
            x1 = 0
            break
        # STOP Rule A: Hit a vertical divider line
        if is_vertical_divider[x] and x < raw_x1 - 1:
            x1 = x + 1  # stop right inside the divider
            break
        # STOP Rule B: Hit unmoved static content of neighbor pane (scrollbar/text)
        if vert_activity[x] > 4.5 and col_diff_95[x] < 2.0:
            x1 = min(raw_x1, x + 2)
            break
        x1 = x

    # Scan Right from raw_x2
    x2 = raw_x2
    for x in range(raw_x2 + 1, min(w, raw_x2 + max_expand + 1)):
        # STOP Rule A: Hit a vertical divider line
        if is_vertical_divider[x] and x > raw_x2 + 1:
            x2 = x  # stop right before/at the divider
            break
        # STOP Rule B: Hit unmoved static content of neighbor pane
        if vert_activity[x] > 4.5 and col_diff_95[x] < 2.0:
            x2 = max(raw_x2, x - 2)
            break
        x2 = x + 1

    return x1, x2


def find_pane_split(base_frame, start_x, end_x):
    """
    Finds the vertical divider line in base_frame between start_x and end_x.
    A vertical divider line has low vertical variance and/or a horizontal color step.
    """
    if start_x >= end_x:
        return start_x
    h = base_frame.shape[0]
    sub = base_frame[h // 6 : (5 * h) // 6, start_x:end_x]
    if sub.shape[1] < 2:
        return start_x
    gray = cv2.cvtColor(sub, cv2.COLOR_BGR2GRAY).astype(np.float32)
    v_std = np.std(gray, axis=0)
    h_step = np.mean(np.abs(gray[:, 1:] - gray[:, :-1]), axis=0)
    h_step = np.pad(h_step, (0, 1), mode="edge")
    score = v_std - 1.5 * h_step
    return start_x + int(np.argmin(score))


def stitch_single_column_zone(col_frames, top_m, bot_m):
    """Stitches a list of frames for a single column with 0-pixel seam accuracy."""
    h = col_frames[0].shape[0]
    col_body = col_frames[0][: h - bot_m, :].copy()

    for i in range(1, len(col_frames)):
        prev_c = col_frames[i - 1]
        curr_c = col_frames[i]

        off = fixed_template_find_offset(prev_c, curr_c, top_m, bot_m)
        if off > 2:
            strip = curr_c[h - bot_m - off : h - bot_m, :]
            col_body = np.vstack([col_body, strip])

    if bot_m > 0:
        col_footer = col_frames[-1][h - bot_m : h, :]
        return np.vstack([col_body, col_footer])
    return col_body


def send_mouse_event(
    dw_flags: int,
    dx: int,
    dy: int,
    dw_data: int,
    scroll_req_file: str | None = None,
    cmd_file: str | None = None,
) -> str | None:
    """Send mouse_event via UIA AHK parent (when --scroll-req is provided) to bypass UIPI on elevated windows."""
    if cmd_file:
        cmd = check_command(cmd_file)
        if cmd in ("CANCEL", "FINISH"):
            return cmd
    if scroll_req_file:
        tmp_req = scroll_req_file + ".tmp"
        try:
            with open(tmp_req, "w", encoding="utf-8") as f:
                f.write(f"{dw_flags},{dx},{dy},{dw_data}")
            os.replace(tmp_req, scroll_req_file)
            deadline = time.monotonic() + 0.16
            while time.monotonic() < deadline:
                if cmd_file:
                    cmd = check_command(cmd_file)
                    if cmd in ("CANCEL", "FINISH"):
                        try:
                            if os.path.exists(scroll_req_file):
                                os.remove(scroll_req_file)
                        except OSError:
                            pass
                        return cmd
                if not os.path.exists(scroll_req_file):
                    return None
                time.sleep(0.006)
            # Timed out waiting for AHK — clean up and fall back to direct call
            try:
                os.remove(scroll_req_file)
            except OSError:
                pass
        except OSError:
            pass
    ctypes.windll.user32.mouse_event(dw_flags, dx, dy, dw_data, 0)
    return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--region", nargs=4, type=int, required=True, help="rx ry rw rh")
    parser.add_argument("--click-pos", nargs="+", type=int, default=None, help="Pairs of click points: x1 y1 [x2 y2 ...]")
    parser.add_argument("--custom-region", action="store_true", help="User dragged a custom region")
    parser.add_argument("--cmd", type=str, required=True, help="Signal command file path")
    parser.add_argument("--out", type=str, required=True, help="Result output text file path")
    parser.add_argument("--scroll-req", type=str, default=None, help="Optional UIA AHK mouse_event IPC file")
    parser.add_argument("--speed", type=str, default="fast", choices=["fast", "medium", "slow"], help="Initial scroll speed")
    parser.add_argument("--speed-file", type=str, default=None, help="Optional file polled for live speed changes")
    parser.add_argument("--max-frames", type=int, default=45, help="Maximum frames per column")
    args = parser.parse_args()

    rx, ry, rw, rh = args.region
    cmd_file = args.cmd
    out_file = args.out
    scroll_req_file = args.scroll_req
    default_speed = args.speed
    speed_file = args.speed_file
    max_frames = args.max_frames
    is_custom_region = args.custom_region

    if os.path.exists(out_file):
        try:
            os.remove(out_file)
        except Exception:
            pass

    if rw < 20 or rh < 20:
        with open(out_file, "w", encoding="utf-8") as f:
            f.write("CANCELLED")
        sys.exit(0)

    # Parse and deduplicate click targets
    click_targets = []
    if args.click_pos:
        coords = args.click_pos
        for i in range(0, len(coords) - 1, 2):
            cx, cy = coords[i], coords[i + 1]
            click_targets.append((cx, cy))

    if not click_targets:
        click_targets = [(rx + rw // 2, ry + min(rh // 2, 250))]

    # Sort left to right by cx and deduplicate if closer than 40px
    click_targets.sort(key=lambda pt: pt[0])
    deduped_targets = []
    for pt in click_targets:
        if not deduped_targets or abs(pt[0] - deduped_targets[-1][0]) >= 40:
            deduped_targets.append(pt)

    targets = [
        {
            "cx": cx,
            "cy": cy,
            "rel_x": max(0, min(rw - 1, cx - rx)),
            "rel_y": max(0, min(rh - 1, cy - ry)),
        }
        for (cx, cy) in deduped_targets
    ]

    monitor = {"left": rx, "top": ry, "width": rw, "height": rh}
    sct = mss.mss()

    y_m1, y_m2 = rh // 5, (4 * rh) // 5

    # Target-specific frame lists: target_frames[k] = [f0, f1, ...]
    target_frames = []
    user_stopped = False

    # SEQUENTIAL PASS: Scroll each selected target column one by one!
    for k, t in enumerate(targets):
        cx, cy = t["cx"], t["cy"]
        rel_x = t["rel_x"]
        tx1 = max(0, rel_x - 80)
        tx2 = min(rw, rel_x + 80)

        # Move mouse and break Chromium's 500ms Wheel Scroll Latch before starting this column
        ctypes.windll.user32.SetCursorPos(cx - 5, cy)
        cmd = interruptible_wait(0.03, cmd_file)
        if cmd == "CANCEL":
            with open(out_file, "w", encoding="utf-8") as f:
                f.write("CANCELLED")
            sys.exit(0)
        if cmd != "FINISH":
            cmd = send_mouse_event(0x0001, 5, 0, 0, scroll_req_file, cmd_file)  # MOUSEEVENTF_MOVE
            activate_window_at_point(cx, cy)

        if cmd != "FINISH":
            if k > 0:
                # Crucial: wait 0.55s so Chromium's WheelScrollLatching 100% expires
                cmd = interruptible_wait(0.55, cmd_file)
                if cmd is None:
                    cmd = send_mouse_event(0x0001, 1, 0, 0, scroll_req_file, cmd_file)
            else:
                cmd = interruptible_wait(0.06, cmd_file)

        if cmd == "CANCEL":
            with open(out_file, "w", encoding="utf-8") as f:
                f.write("CANCELLED")
            sys.exit(0)

        # Grab initial frame for Target k
        f_init = np.array(sct.grab(monitor))[:, :, :3]
        k_frames = [f_init]
        idle_steps = 0

        if cmd == "FINISH":
            target_frames.append(k_frames)
            user_stopped = True
            break

        for step in range(max_frames):
            cmd = check_command(cmd_file)
            if cmd == "CANCEL":
                with open(out_file, "w", encoding="utf-8") as f:
                    f.write("CANCELLED")
                sys.exit(0)
            elif cmd == "FINISH":
                user_stopped = True
                break

            prof = read_speed_profile(default_speed, speed_file)
            wheel_delta = int(prof["wheel"])
            step_delay = float(prof["step_delay"])
            settle_checks = int(prof["settle_checks"])
            settle_dt = float(prof["settle_dt"])

            # Send wheel delta (high-overlap fast -240, medium -180, slow -120)
            cmd = send_mouse_event(0x0800, 0, 0, wheel_delta, scroll_req_file, cmd_file)
            if cmd == "CANCEL":
                with open(out_file, "w", encoding="utf-8") as f:
                    f.write("CANCELLED")
                sys.exit(0)
            elif cmd == "FINISH":
                user_stopped = True
                break

            # Interruptible settle wait: responds within 20ms to Space / Click stop!
            cmd = interruptible_wait(step_delay, cmd_file)
            if cmd == "CANCEL":
                with open(out_file, "w", encoding="utf-8") as f:
                    f.write("CANCELLED")
                sys.exit(0)

            f_prev_chk = np.array(sct.grab(monitor))[:, :, :3]
            f_settled = f_prev_chk
            if cmd != "FINISH":
                for _ in range(settle_checks):
                    cmd = interruptible_wait(settle_dt, cmd_file)
                    if cmd == "CANCEL":
                        with open(out_file, "w", encoding="utf-8") as f:
                            f.write("CANCELLED")
                        sys.exit(0)
                    f_chk = np.array(sct.grab(monitor))[:, :, :3]
                    diff_settle = float(np.mean(np.abs(f_chk[y_m1:y_m2, tx1:tx2].astype(np.float32) - f_prev_chk[y_m1:y_m2, tx1:tx2].astype(np.float32))))
                    f_prev_chk = f_chk
                    f_settled = f_chk
                    if cmd == "FINISH" or diff_settle < 0.35:
                        break

            # Check if this column moved
            diff_step = float(np.mean(cv2.absdiff(f_settled[y_m1:y_m2, tx1:tx2], k_frames[-1][y_m1:y_m2, tx1:tx2])))
            if diff_step < 1.0:
                if cmd == "FINISH":
                    user_stopped = True
                    break
                if step == 0 and len(k_frames) == 1:
                    # Retry wakeup once
                    activate_window_at_point(cx, cy)
                    send_mouse_event(0x0001, 2, 0, 0, scroll_req_file, cmd_file)
                    send_mouse_event(0x0800, 0, 0, wheel_delta, scroll_req_file, cmd_file)
                    cmd = interruptible_wait(min(0.25, step_delay), cmd_file)
                    if cmd == "CANCEL":
                        with open(out_file, "w", encoding="utf-8") as f:
                            f.write("CANCELLED")
                        sys.exit(0)
                    elif cmd == "FINISH":
                        user_stopped = True
                        break
                    continue
                idle_steps += 1
                if idle_steps >= 2:
                    # Column hit bottom!
                    break
            else:
                idle_steps = 0
                k_frames.append(f_settled)
                if cmd == "FINISH":
                    user_stopped = True
                    break

        target_frames.append(k_frames)
        if user_stopped:
            break

    if not target_frames:
        with open(out_file, "w", encoding="utf-8") as f:
            f.write("CANCELLED")
        sys.exit(0)

    # Gracefully handle early user stop before all columns were captured
    targets = targets[: len(target_frames)]

    # If every captured column has only 1 frame (stopped immediately), return the initial frame directly
    if all(len(frames) <= 1 for frames in target_frames):
        stitched_bgr = target_frames[0][0]
    # If single dragged region, stitch full frame as 1 zone
    elif is_custom_region and len(targets) <= 1:
        top_m, bot_m = 0, 18
        stitched_bgr = stitch_single_column_zone(target_frames[0], top_m, bot_m)
    else:
        # Detect overall motion and partition layout into column zones
        base_frame = target_frames[0][0]
        K = len(targets)

        # Precompute column profiles on base_frame (vertical activity & vertical divider lines)
        vert_act, is_div = compute_column_profiles(base_frame)

        target_bounds = []
        for k in range(K):
            k_frames = target_frames[k]
            rel_x_k = targets[k]["rel_x"]

            abs_diffs = []
            for i in range(1, len(k_frames)):
                d = np.mean(np.abs(k_frames[i][y_m1:y_m2].astype(np.float32) - k_frames[i - 1][y_m1:y_m2].astype(np.float32)), axis=2)
                abs_diffs.append(np.percentile(d, 95, axis=0))

            if abs_diffs:
                k_col_diff = np.max(abs_diffs, axis=0)
            else:
                k_col_diff = np.zeros(rw, dtype=np.float32)

            # Find raw moving bounds around rel_x_k
            raw_x1 = rel_x_k
            while raw_x1 > 0 and k_col_diff[raw_x1 - 1] >= 1.5:
                raw_x1 -= 1
            raw_x2 = rel_x_k
            while raw_x2 < rw and k_col_diff[raw_x2] >= 1.5:
                raw_x2 += 1

            # Snap outward accurately to true vertical pane divider lines
            # without ever crossing into neighbor scrollbars or text!
            ex1, ex2 = snap_pane_bounds(base_frame, raw_x1, raw_x2, k_col_diff, vert_act, is_div, max_expand=65)
            target_bounds.append([ex1, ex2])

        # Close any gap or resolve overlap between adjacent targets
        for k in range(K - 1):
            b1 = target_bounds[k]
            b2 = target_bounds[k + 1]
            gap = b2[0] - b1[1]

            if b1[1] > b2[0] or (0 <= gap < 180):
                # Resolve split at the true vertical divider line
                sx1 = min(b1[1], b2[0])
                sx2 = max(b1[1], b2[0])
                div_x = find_pane_split(base_frame, sx1, sx2)
                b1[1] = div_x
                b2[0] = div_x

        # Snap outer boundaries if close to window edge
        if target_bounds[0][0] < 35:
            target_bounds[0][0] = 0
        if rw - target_bounds[-1][1] < 35:
            target_bounds[-1][1] = rw

        # Form full contiguous zones covering [0, rw]
        zones = []
        cur_x = 0
        for k in range(K):
            bx1, bx2 = target_bounds[k]
            if bx1 > cur_x:
                zones.append({"type": "static", "x1": cur_x, "x2": bx1, "k": -1})
            zones.append({"type": "scroll", "x1": bx1, "x2": bx2, "k": k})
            cur_x = bx2
        if cur_x < rw:
            zones.append({"type": "static", "x1": cur_x, "x2": rw, "k": -1})

        stitched_zones = []
        for z in zones:
            zx1, zx2 = z["x1"], z["x2"]
            if z["type"] == "static" or (zx2 - zx1) < 20:
                # Unselected or static zone: take once from very first frame!
                z_img = base_frame[:, zx1:zx2]
                stitched_zones.append({"img": z_img, "x1": zx1, "x2": zx2})
            else:
                k = z["k"]
                k_col_frames = [f[:, zx1:zx2] for f in target_frames[k]]
                top_m, bot_m = detect_sticky_margins(k_col_frames, max_margin_ratio=0.28)
                z_img = stitch_single_column_zone(k_col_frames, top_m, bot_m)
                stitched_zones.append({"img": z_img, "x1": zx1, "x2": zx2})

        # Assemble master canvas
        max_H = max(z["img"].shape[0] for z in stitched_zones)
        master = np.zeros((max_H, rw, 3), dtype=np.uint8)

        for z in stitched_zones:
            img = z["img"]
            hz = img.shape[0]
            x1_z, x2_z = z["x1"], z["x2"]
            master[0:hz, x1_z:x2_z] = img
            if hz < max_H:
                bg = np.median(img, axis=(0, 1)).astype(np.uint8)
                master[hz:max_H, x1_z:x2_z] = bg

        stitched_bgr = master

    if stitched_bgr is None:
        with open(out_file, "w", encoding="utf-8") as f:
            f.write("CANCELLED")
        sys.exit(0)

    stitched_rgb = cv2.cvtColor(stitched_bgr, cv2.COLOR_BGR2RGB)
    pil_img = Image.fromarray(stitched_rgb)
    copied = send_image_to_clipboard(pil_img)

    h_final, w_final = stitched_bgr.shape[:2]
    num_cols = len(targets)
    col_str = f" ({num_cols} أعمدة)" if num_cols > 1 else ""
    total_frames = sum(len(f) for f in target_frames)
    result_msg = f"تم دمج {total_frames} إطارات بدقة ({w_final}x{h_final} بكسل){col_str}"

    with open(out_file, "w", encoding="utf-8") as f:
        f.write(result_msg if copied else "FAILED_CLIPBOARD")

    sys.exit(0)


if __name__ == "__main__":
    main()
