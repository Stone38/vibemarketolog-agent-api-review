"""Детерминированные проверки результата.

Каждая проверка возвращает (passed, evidence) — число или факт, а не мнение.
Проверяется только то, что было явно и недвусмысленно затребовано в промпте.
"""
import subprocess, json
import numpy as np
from PIL import Image


def _rgb(path):
    im = Image.open(path).convert("RGB")
    return im, np.asarray(im).astype(np.int16)


def artifact_fetchable(path):
    ok = path is not None and path.exists() and path.stat().st_size > 1024
    return ok, {"bytes": path.stat().st_size if ok else 0}


def aspect_ratio(path, expect, tol=0.03):
    im, _ = _rgb(path)
    w, h = im.size
    actual = w / h
    return abs(actual - expect) / expect <= tol, {"wh": f"{w}x{h}", "actual": round(actual, 4), "expect": round(expect, 4)}


def border_purity(path, color, min_share=0.95, band=24, tol=12):
    """Доля пикселей заданного цвета в рамке шириной band."""
    _, a = _rgb(path)
    h, w, _ = a.shape
    band = min(band, h // 4, w // 4)
    frame = np.concatenate([
        a[:band].reshape(-1, 3), a[-band:].reshape(-1, 3),
        a[:, :band].reshape(-1, 3), a[:, -band:].reshape(-1, 3)])
    hit = (np.abs(frame - np.array(color)).max(axis=1) <= tol).mean()
    return hit >= min_share, {"share": round(float(hit), 4), "min_share": min_share}


def is_grayscale(path, max_colored_share=0.02, sat_thr=28):
    im = Image.open(path).convert("HSV")
    s = np.asarray(im)[:, :, 1]
    colored = float((s > sat_thr).mean())
    return colored <= max_colored_share, {"colored_share": round(colored, 4), "sat_p99": int(np.percentile(s, 99))}


def not_blank(path, min_std=8):
    im, _ = _rgb(path)
    g = np.asarray(im.convert("L")).astype(np.float32)
    return float(g.std()) >= min_std, {"std": round(float(g.std()), 2)}


def subject_coverage(path, lo=0.02, hi=0.85):
    """Доля пикселей, отличающихся от цвета фона (берётся из углов)."""
    _, a = _rgb(path)
    corners = np.concatenate([a[:8, :8].reshape(-1, 3), a[:8, -8:].reshape(-1, 3),
                              a[-8:, :8].reshape(-1, 3), a[-8:, -8:].reshape(-1, 3)])
    bg = np.median(corners, axis=0)
    diff = np.abs(a - bg).max(axis=2)
    share = float((diff > 30).mean())
    return lo <= share <= hi, {"subject_share": round(share, 4)}


def no_text(path, min_conf=55, min_len=2):
    """OCR. Учитываются только уверенно распознанные последовательности букв/цифр."""
    import pytesseract
    from PIL import Image as I
    d = pytesseract.image_to_data(I.open(path), output_type=pytesseract.Output.DICT)
    found = []
    for txt, conf in zip(d["text"], d["conf"]):
        try:
            c = float(conf)
        except Exception:
            continue
        t = (txt or "").strip()
        if c >= min_conf and len(t) >= min_len and any(ch.isalnum() for ch in t):
            found.append({"text": t, "conf": c})
    return len(found) == 0, {"detected": found[:8], "count": len(found)}


def probe_media(path):
    out = subprocess.run(["ffprobe", "-v", "quiet", "-print_format", "json",
                          "-show_format", "-show_streams", str(path)],
                         capture_output=True, text=True).stdout
    try:
        return json.loads(out)
    except Exception:
        return {}


def media_duration(path, expect_s, tol_s=1.0):
    info = probe_media(path)
    dur = float(info.get("format", {}).get("duration") or 0)
    return abs(dur - expect_s) <= tol_s, {"duration_s": round(dur, 2), "expect_s": expect_s}


def audio_not_silent(path, min_rms_db=-45):
    # -v error глушит вывод volumedetect: он пишется на уровне info
    r = subprocess.run(["ffmpeg", "-i", str(path), "-af", "volumedetect",
                        "-f", "null", "-"], capture_output=True, text=True).stderr
    mean = None
    for line in r.splitlines():
        if "mean_volume:" in line:
            mean = float(line.split("mean_volume:")[1].split("dB")[0])
    return (mean is not None and mean > min_rms_db), {"mean_volume_db": mean}


def video_not_black(path, min_std=6):
    """Средний разброс яркости по трём кадрам."""
    import tempfile, os
    stds = []
    with tempfile.TemporaryDirectory() as td:
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", "fps=1/2",
                        "-frames:v", "3", os.path.join(td, "f%02d.png")], capture_output=True)
        for f in sorted(os.listdir(td)):
            g = np.asarray(Image.open(os.path.join(td, f)).convert("L")).astype(np.float32)
            stds.append(float(g.std()))
    return (bool(stds) and max(stds) >= min_std), {"frame_stds": [round(s, 1) for s in stds]}
