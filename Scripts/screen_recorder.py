# -*- coding: utf-8 -*-
"""
FlxAHK Screen Recorder Engine (MP4 with System Audio / Mic + Silent GIF)
Used by Scripts/FlxScreenRecorder.ahk (Flx + Ctrl + S)
"""

import argparse
import collections
import ctypes
import datetime
import os
import shutil
import struct
import subprocess
import sys
import threading
import time
import wave
from ctypes import POINTER, Structure, byref, c_int64, c_ubyte, c_uint16, c_uint32, c_uint64, c_void_p, cast

import numpy as np

# Per-Monitor DPI Awareness v2
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

sys.coinit_flags = 0
import comtypes
from comtypes import CLSCTX_ALL, COMMETHOD, GUID, HRESULT, IUnknown

CREATE_NO_WINDOW = 0x08000000


class WAVEFORMATEX(Structure):
    _fields_ = [
        ("wFormatTag", c_uint16),
        ("nChannels", c_uint16),
        ("nSamplesPerSec", c_uint32),
        ("nAvgBytesPerSec", c_uint32),
        ("nBlockAlign", c_uint16),
        ("wBitsPerSample", c_uint16),
        ("cbSize", c_uint16),
    ]


class WAVEFORMATEXTENSIBLE(Structure):
    _fields_ = [
        ("Format", WAVEFORMATEX),
        ("Samples", c_uint16),
        ("dwChannelMask", c_uint32),
        ("SubFormat", GUID),
    ]


IID_IMMDeviceEnumerator = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
CLSID_MMDeviceEnumerator = GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}")
IID_IAudioClient = GUID("{1CB9AD4C-DBFA-4c32-B178-C2F568A703B2}")
IID_IAudioCaptureClient = GUID("{C8ADBD64-E71E-48a0-A4DE-185C395CD317}")
IID_IAudioRenderClient = GUID("{F294ACFC-3146-4483-A7BF-ADDCA7C260E2}")
KSDATAFORMAT_SUBTYPE_IEEE_FLOAT = GUID("{00000003-0000-0010-8000-00aa00389b71}")


class IMMDevice(IUnknown):
    _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
    _methods_ = [
        COMMETHOD([], HRESULT, "Activate",
                  (["in"], POINTER(GUID), "iid"),
                  (["in"], c_uint32, "dwClsCtx"),
                  (["in"], c_void_p, "pActivationParams"),
                  (["out"], POINTER(POINTER(IUnknown)), "ppInterface")),
        COMMETHOD([], HRESULT, "OpenPropertyStore",
                  (["in"], c_uint32, "stgmAccess"),
                  (["out"], POINTER(c_void_p), "ppProperties")),
        COMMETHOD([], HRESULT, "GetId", (["out"], POINTER(ctypes.c_wchar_p), "ppstrId")),
        COMMETHOD([], HRESULT, "GetState", (["out"], POINTER(c_uint32), "pdwState")),
    ]


class IMMDeviceEnumerator(IUnknown):
    _iid_ = IID_IMMDeviceEnumerator
    _methods_ = [
        COMMETHOD([], HRESULT, "EnumAudioEndpoints",
                  (["in"], c_uint32, "dataFlow"),
                  (["in"], c_uint32, "dwStateMask"),
                  (["out"], POINTER(c_void_p), "ppDevices")),
        COMMETHOD([], HRESULT, "GetDefaultAudioEndpoint",
                  (["in"], c_uint32, "dataFlow"),
                  (["in"], c_uint32, "role"),
                  (["out"], POINTER(POINTER(IMMDevice)), "ppEndpoint")),
    ]


class IAudioClient(IUnknown):
    _iid_ = IID_IAudioClient
    _methods_ = [
        COMMETHOD([], HRESULT, "Initialize",
                  (["in"], c_uint32, "ShareMode"),
                  (["in"], c_uint32, "StreamFlags"),
                  (["in"], c_int64, "hnsBufferDuration"),
                  (["in"], c_int64, "hnsPeriodicity"),
                  (["in"], POINTER(WAVEFORMATEX), "pFormat"),
                  (["in"], c_void_p, "AudioSessionGuid")),
        COMMETHOD([], HRESULT, "GetBufferSize", (["out"], POINTER(c_uint32), "pNumBufferFrames")),
        COMMETHOD([], HRESULT, "GetStreamLatency", (["out"], POINTER(c_int64), "phnsLatency")),
        COMMETHOD([], HRESULT, "GetCurrentPadding", (["out"], POINTER(c_uint32), "pNumPaddingFrames")),
        COMMETHOD([], HRESULT, "IsFormatSupported",
                  (["in"], c_uint32, "ShareMode"),
                  (["in"], POINTER(WAVEFORMATEX), "pFormat"),
                  (["out"], POINTER(POINTER(WAVEFORMATEX)), "ppClosestMatch")),
        COMMETHOD([], HRESULT, "GetMixFormat", (["out"], POINTER(POINTER(WAVEFORMATEX)), "ppDeviceFormat")),
        COMMETHOD([], HRESULT, "GetDevicePeriod",
                  (["out"], POINTER(c_int64), "phnsDefaultDevicePeriod"),
                  (["out"], POINTER(c_int64), "phnsMinimumDevicePeriod")),
        COMMETHOD([], HRESULT, "Start"),
        COMMETHOD([], HRESULT, "Stop"),
        COMMETHOD([], HRESULT, "Reset"),
        COMMETHOD([], HRESULT, "SetEventHandle", (["in"], c_void_p, "eventHandle")),
        COMMETHOD([], HRESULT, "GetService",
                  (["in"], POINTER(GUID), "riid"),
                  (["out"], POINTER(POINTER(IUnknown)), "ppv")),
    ]


class IAudioCaptureClient(IUnknown):
    _iid_ = IID_IAudioCaptureClient
    _methods_ = [
        COMMETHOD([], HRESULT, "GetBuffer",
                  (["out"], POINTER(POINTER(c_ubyte)), "ppData"),
                  (["out"], POINTER(c_uint32), "pNumFramesToRead"),
                  (["out"], POINTER(c_uint32), "pdwFlags"),
                  (["out"], POINTER(c_uint64), "pu64DevicePosition"),
                  (["out"], POINTER(c_uint64), "pu64QPCPosition")),
        COMMETHOD([], HRESULT, "ReleaseBuffer", (["in"], c_uint32, "NumFramesRead")),
        COMMETHOD([], HRESULT, "GetNextPacketSize", (["out"], POINTER(c_uint32), "pNumFramesInNextPacket")),
    ]


class IAudioRenderClient(IUnknown):
    _iid_ = IID_IAudioRenderClient
    _methods_ = [
        COMMETHOD([], HRESULT, "GetBuffer",
                  (["in"], c_uint32, "NumFramesRequested"),
                  (["out"], POINTER(POINTER(c_ubyte)), "ppData")),
        COMMETHOD([], HRESULT, "ReleaseBuffer",
                  (["in"], c_uint32, "NumFramesWritten"),
                  (["in"], c_uint32, "dwFlags")),
    ]


def find_ffmpeg():
    sys_ffmpeg = shutil.which("ffmpeg")
    if sys_ffmpeg:
        return sys_ffmpeg
    local_bins = (
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "ffmpeg.exe"),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "bin", "ffmpeg.exe"),
        r"C:\Program Files\ShareX\ffmpeg.exe",
    )
    for candidate in local_bins:
        if os.path.isfile(candidate):
            return candidate
    return None


def get_default_output_dir():
    out_dir = os.path.join(os.path.expanduser("~"), "Videos", "FlxRecordings")
    os.makedirs(out_dir, exist_ok=True)
    return out_dir


def sanitize_prefix(name):
    if not name:
        return "Screen"
    clean = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in name.strip())
    return clean[:32] or "Screen"


def write_text(path, content):
    if not path:
        return
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
    except Exception:
        pass


def read_cmd(cmd_file):
    if not cmd_file or not os.path.exists(cmd_file):
        return None
    try:
        with open(cmd_file, "r", encoding="utf-8-sig", errors="ignore") as f:
            return f.read().lstrip("\ufeff").strip().upper()
    except Exception:
        return None


def copy_file_to_clipboard(filepath):
    """Copies file to Windows clipboard as CF_HDROP (so Ctrl+V pastes the file)."""
    try:
        import win32clipboard
        # DROPFILES struct: pFiles(I), pt.x(i), pt.y(i), fNC(I), fWide(I) = 20 bytes
        header = struct.pack("IiiII", 20, 0, 0, 0, 1)
        data = header + os.path.abspath(filepath).encode("utf-16-le") + b"\x00\x00\x00\x00"
        for _ in range(5):
            try:
                win32clipboard.OpenClipboard()
                win32clipboard.EmptyClipboard()
                win32clipboard.SetClipboardData(win32clipboard.CF_HDROP, data)
                win32clipboard.CloseClipboard()
                return True
            except Exception:
                time.sleep(0.05)
    except Exception:
        pass
    return False


def format_duration(seconds):
    sec = max(0, int(round(seconds)))
    m, s = divmod(sec, 60)
    h, m = divmod(m, 60)
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def format_size(num_bytes):
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.0f} KB"
    return f"{num_bytes / (1024 * 1024):.1f} MB"


def open_wasapi_loopback(enum):
    dev = enum.GetDefaultAudioEndpoint(0, 0)  # eRender=0, eConsole=0
    unk_cap = dev.Activate(byref(IID_IAudioClient), CLSCTX_ALL, None)
    ac_cap = unk_cap.QueryInterface(IAudioClient)
    wfx_ptr = ac_cap.GetMixFormat()
    wfx = wfx_ptr.contents
    ch = wfx.nChannels
    rate = wfx.nSamplesPerSec
    bits = wfx.wBitsPerSample
    align = wfx.nBlockAlign
    is_float = (wfx.wFormatTag == 3)
    if wfx.wFormatTag == 65534:
        wfx_ext = cast(wfx_ptr, POINTER(WAVEFORMATEXTENSIBLE)).contents
        is_float = (wfx_ext.SubFormat == KSDATAFORMAT_SUBTYPE_IEEE_FLOAT)

    # AUDCLNT_SHAREMODE_SHARED = 0, AUDCLNT_STREAMFLAGS_LOOPBACK = 0x00020000
    ac_cap.Initialize(0, 0x00020000, 10000000, 0, wfx_ptr, 0)
    cap_client = ac_cap.GetService(byref(IID_IAudioCaptureClient)).QueryInterface(IAudioCaptureClient)

    # Silent render client keeps the loopback audio engine clock running during silence
    unk_ren = dev.Activate(byref(IID_IAudioClient), CLSCTX_ALL, None)
    ac_ren = unk_ren.QueryInterface(IAudioClient)
    ac_ren.Initialize(0, 0, 10000000, 0, wfx_ptr, 0)
    ren_buf_frames = ac_ren.GetBufferSize()
    ren_client = ac_ren.GetService(byref(IID_IAudioRenderClient)).QueryInterface(IAudioRenderClient)
    _ = ren_client.GetBuffer(ren_buf_frames)
    ren_client.ReleaseBuffer(ren_buf_frames, 2)

    ac_ren.Start()
    ac_cap.Start()
    return ac_cap, cap_client, ac_ren, ren_client, ren_buf_frames, ch, rate, bits, align, is_float


def wasapi_loopback_worker(wav_path, recording_active, stop_event, status_dict):
    try:
        comtypes.CoInitializeEx(0)
    except Exception:
        pass

    wf = None
    ac_cap = ac_ren = None
    target_rate = 48000
    target_ch = 2

    try:
        enum = comtypes.CoCreateInstance(CLSID_MMDeviceEnumerator, IMMDeviceEnumerator, CLSCTX_ALL)
        try:
            (ac_cap, cap_client, ac_ren, ren_client, ren_buf_frames,
             ch, rate, bits, align, is_float) = open_wasapi_loopback(enum)
            target_rate = rate
            target_ch = ch
        except Exception as e:
            status_dict["loopback_warn"] = str(e)
            # Fallback: silent WAV generator if no audio output device exists
            wf = wave.open(wav_path, "wb")
            wf.setnchannels(2)
            wf.setsampwidth(2)
            wf.setframerate(48000)
            recording_active.wait(timeout=10)
            t_last = time.perf_counter()
            while not stop_event.is_set():
                time.sleep(0.02)
                now = time.perf_counter()
                frames = int((now - t_last) * 48000)
                if frames > 0:
                    wf.writeframes(b"\x00" * (frames * 4))
                    t_last = now
            return

        wf = wave.open(wav_path, "wb")
        wf.setnchannels(target_ch)
        wf.setsampwidth(2)
        wf.setframerate(target_rate)

        while not stop_event.is_set():
            try:
                pad = ac_ren.GetCurrentPadding()
                avail = ren_buf_frames - pad
                if avail > 0:
                    _ = ren_client.GetBuffer(avail)
                    ren_client.ReleaseBuffer(avail, 2)

                pkt = cap_client.GetNextPacketSize()
                while pkt > 0:
                    data_ptr, frames, flags, _, _ = cap_client.GetBuffer()
                    if frames > 0 and recording_active.is_set():
                        if flags & 2:  # AUDCLNT_BUFFERFLAGS_SILENT
                            pcm = np.zeros((frames * ch,), dtype=np.int16)
                        else:
                            nbytes = frames * align
                            raw = ctypes.string_at(data_ptr, nbytes)
                            if is_float and bits == 32:
                                arr = np.frombuffer(raw, dtype=np.float32)
                                pcm = np.clip(arr * 32767.0, -32768.0, 32767.0).astype(np.int16)
                            elif bits == 16:
                                pcm = np.frombuffer(raw, dtype=np.int16)
                            else:
                                pcm = np.zeros((frames * ch,), dtype=np.int16)
                        if ch != target_ch:
                            pcm_2d = pcm.reshape(-1, ch)
                            if target_ch == 2 and ch == 1:
                                pcm = np.repeat(pcm_2d, 2, axis=1).reshape(-1)
                            elif ch > target_ch:
                                pcm = pcm_2d[:, :target_ch].reshape(-1)
                        wf.writeframes(pcm.tobytes())
                    cap_client.ReleaseBuffer(frames)
                    if frames == 0:
                        break
                    pkt = cap_client.GetNextPacketSize()
            except comtypes.COMError:
                # Device switched/invalidated mid-recording: pad brief silence & reopen
                try:
                    if ac_cap:
                        ac_cap.Stop()
                    if ac_ren:
                        ac_ren.Stop()
                except Exception:
                    pass
                time.sleep(0.15)
                try:
                    (ac_cap, cap_client, ac_ren, ren_client, ren_buf_frames,
                     ch, rate, bits, align, is_float) = open_wasapi_loopback(enum)
                except Exception:
                    pass
            time.sleep(0.005)
    except Exception as e:
        status_dict["loopback_err"] = str(e)
    finally:
        try:
            if wf:
                wf.close()
        except Exception:
            pass
        for obj in (ac_cap, ac_ren):
            try:
                if obj:
                    obj.Stop()
            except Exception:
                pass


def mic_worker(wav_path, recording_active, stop_event, status_dict):
    try:
        import sounddevice as sd
        dev_info = sd.query_devices(kind="input")
        rate = int(dev_info.get("default_samplerate", 48000)) or 48000
        ch = min(2, max(1, int(dev_info.get("max_input_channels", 1))))

        wf = wave.open(wav_path, "wb")
        wf.setnchannels(ch)
        wf.setsampwidth(2)
        wf.setframerate(rate)

        def callback(indata, frames, time_info, status):
            if recording_active.is_set() and not stop_event.is_set():
                wf.writeframes(indata.tobytes())

        try:
            with sd.InputStream(samplerate=rate, channels=ch, dtype="int16", callback=callback):
                while not stop_event.is_set():
                    time.sleep(0.02)
        finally:
            wf.close()
    except Exception as e:
        status_dict["mic_err"] = str(e)


def drain_stream(stream, on_first_frame=None, tail_lines=None):
    fired = False
    try:
        for raw_line in iter(stream.readline, b""):
            line = raw_line.decode("utf-8", errors="ignore").strip()
            if tail_lines is not None and line:
                tail_lines.append(line)
            if not fired and on_first_frame and line.startswith("frame="):
                fired = True
                on_first_frame()
    except Exception:
        pass
    finally:
        if not fired and on_first_frame:
            on_first_frame()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["mp4", "gif"], default="mp4")
    parser.add_argument("--region", nargs=4, type=int, required=True)
    parser.add_argument("--mic", type=int, default=0)
    parser.add_argument("--prefix", default="Screen")
    parser.add_argument("--out-dir", default="")
    parser.add_argument("--cmd", required=True)
    parser.add_argument("--result", required=True)
    parser.add_argument("--state", required=True)
    args = parser.parse_args()

    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        write_text(args.result, "ERROR|لم يتم العثور على FFmpeg")
        return

    x, y, w, h = args.region
    w = max(32, w & ~1)
    h = max(32, h & ~1)

    out_dir = args.out_dir or get_default_output_dir()
    os.makedirs(out_dir, exist_ok=True)
    ts = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    prefix = sanitize_prefix(args.prefix)
    ext = "mp4" if args.mode == "mp4" else "gif"
    final_path = os.path.join(out_dir, f"{prefix}_{ts}.{ext}")

    temp_id = f"{os.getpid()}_{int(time.time())}"
    temp_dir = os.environ.get("TEMP", out_dir)
    raw_vid = os.path.join(temp_dir, f"flx_raw_vid_{temp_id}.mp4")
    raw_sys = os.path.join(temp_dir, f"flx_raw_sys_{temp_id}.wav")
    raw_mic = os.path.join(temp_dir, f"flx_raw_mic_{temp_id}.wav")

    recording_active = threading.Event()
    stop_event = threading.Event()
    audio_status = {}
    threads = []

    if args.mode == "mp4":
        t_sys = threading.Thread(
            target=wasapi_loopback_worker,
            args=(raw_sys, recording_active, stop_event, audio_status),
            daemon=True,
        )
        t_sys.start()
        threads.append(t_sys)

        if args.mic:
            t_mic = threading.Thread(
                target=mic_worker,
                args=(raw_mic, recording_active, stop_event, audio_status),
                daemon=True,
            )
            t_mic.start()
            threads.append(t_mic)

    fps = "30" if args.mode == "mp4" else "15"
    vcodec_args = (
        ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "21", "-pix_fmt", "yuv420p"]
        if args.mode == "mp4"
        else ["-c:v", "libx264", "-r", "15", "-preset", "ultrafast", "-tune", "zerolatency", "-qp", "0"]
    )

    ff_cmd = [
        ffmpeg,
        "-f", "gdigrab",
        "-thread_queue_size", "1024",
        "-rtbufsize", "256M",
        "-framerate", fps,
        "-offset_x", str(x),
        "-offset_y", str(y),
        "-video_size", f"{w}x{h}",
        "-draw_mouse", "1",
        "-i", "desktop",
        *vcodec_args,
        "-progress", "pipe:1",
        "-nostats",
        "-y", raw_vid,
    ]

    stderr_tail = collections.deque(maxlen=30)
    proc = subprocess.Popen(
        ff_cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=CREATE_NO_WINDOW,
    )

    rec_start_time = [time.perf_counter()]

    def on_first_frame():
        rec_start_time[0] = time.perf_counter()
        recording_active.set()
        write_text(args.state, "RECORDING")

    t_out = threading.Thread(target=drain_stream, args=(proc.stdout, on_first_frame, None), daemon=True)
    t_err = threading.Thread(target=drain_stream, args=(proc.stderr, None, stderr_tail), daemon=True)
    t_out.start()
    t_err.start()

    # Wait up to 3s for first frame event
    recording_active.wait(timeout=3.0)
    if not recording_active.is_set():
        recording_active.set()
        write_text(args.state, "RECORDING")

    action = "STOP"
    while proc.poll() is None:
        cmd = read_cmd(args.cmd)
        if cmd in ("STOP", "CANCEL"):
            action = cmd
            break
        time.sleep(0.05)

    # Stop FFmpeg gracefully
    if proc.poll() is None:
        try:
            proc.stdin.write(b"q\n")
            proc.stdin.flush()
        except Exception:
            pass
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.terminate()
            proc.wait(timeout=5)

    stop_event.set()
    rec_elapsed = max(0.5, time.perf_counter() - rec_start_time[0])
    for t in threads:
        t.join(timeout=4)

    if action == "CANCEL" or not os.path.isfile(raw_vid) or os.path.getsize(raw_vid) < 256:
        for p in (raw_vid, raw_sys, raw_mic):
            try:
                if os.path.exists(p):
                    os.remove(p)
            except Exception:
                pass
        if action == "CANCEL":
            write_text(args.result, "CANCELLED")
        else:
            err_msg = " | ".join(list(stderr_tail)[-3:]) or "فشل التقاط الفيديو"
            write_text(args.result, f"ERROR|{err_msg}")
        return

    write_text(args.state, "PROCESSING")

    try:
        if args.mode == "mp4":
            has_sys = os.path.isfile(raw_sys) and os.path.getsize(raw_sys) > 44
            has_mic = args.mic and os.path.isfile(raw_mic) and os.path.getsize(raw_mic) > 44

            if has_sys and has_mic:
                mux_cmd = [
                    ffmpeg, "-i", raw_vid, "-i", raw_sys, "-i", raw_mic,
                    "-filter_complex", "[1:a][2:a]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,alimiter=limit=0.95[aout]",
                    "-map", "0:v", "-map", "[aout]",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                    "-shortest", "-movflags", "+faststart", "-y", final_path,
                ]
            elif has_sys:
                mux_cmd = [
                    ffmpeg, "-i", raw_vid, "-i", raw_sys,
                    "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                    "-shortest", "-movflags", "+faststart", "-y", final_path,
                ]
            elif has_mic:
                mux_cmd = [
                    ffmpeg, "-i", raw_vid, "-i", raw_mic,
                    "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                    "-shortest", "-movflags", "+faststart", "-y", final_path,
                ]
            else:
                mux_cmd = [
                    ffmpeg, "-i", raw_vid,
                    "-c:v", "copy", "-movflags", "+faststart", "-y", final_path,
                ]

            subprocess.run(
                mux_cmd, check=True,
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                creationflags=CREATE_NO_WINDOW,
            )
        else:
            gif_cmd = [
                ffmpeg, "-i", raw_vid,
                "-lavfi", "palettegen=stats_mode=full[palette],[0:v][palette]paletteuse=dither=sierra2_4a",
                "-y", final_path,
            ]
            subprocess.run(
                gif_cmd, check=True,
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                creationflags=CREATE_NO_WINDOW,
            )
    except subprocess.CalledProcessError as e:
        err_txt = (e.stderr or b"").decode("utf-8", errors="ignore").strip().splitlines()
        msg = err_txt[-1] if err_txt else "فشل معالجة الملف"
        write_text(args.result, f"ERROR|{msg}")
        return
    finally:
        for p in (raw_vid, raw_sys, raw_mic):
            try:
                if os.path.exists(p):
                    os.remove(p)
            except Exception:
                pass

    if not os.path.isfile(final_path):
        write_text(args.result, "ERROR|لم يتم إنشاء الملف النهائي")
        return

    copy_file_to_clipboard(final_path)
    dur_str = format_duration(rec_elapsed)
    size_str = format_size(os.path.getsize(final_path))
    write_text(args.result, f"OK|{final_path}|{dur_str}|{size_str}")


if __name__ == "__main__":
    main()
