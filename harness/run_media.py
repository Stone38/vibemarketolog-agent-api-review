"""Блоки 3-4-6: видео, озвучка, музыка.

Видео заказывается с resolution="4320p" — значения нет в enum модели (480p/720p).
Если генерация пройдёт и спишет деньги, это доказывает на проде, что strict=true
не проверяет значения enum, а не только на dry-run.
"""
import json, time
import client as C
import checks as K

JOBS = [
    ("video_enum_probe", {
        "type": "video", "model": "grok-ttv",
        "prompt": "a red apple rotating slowly on a white table, studio light",
        "duration": 5, "resolution": "4320p", "aspect_ratio": "16:9",
    }, [("duration_5s", lambda p: K.media_duration(p, 5, tol_s=1.0)),
        ("not_black", K.video_not_black)], "mp4"),

    ("voice_ru", {
        "type": "voice", "model": "gemini-flash-tts",
        "prompt": "Здравствуйте! Это проверка синтеза речи на русском языке. "
                  "Пожалуйста, обратите внимание на длительность и качество звука.",
        "voice_name": "Kore",
    }, [("not_silent", K.audio_not_silent)], "wav"),

    ("voice_enum_probe", {
        "type": "voice", "model": "gemini-flash-tts",
        "prompt": "Короткая проверка стиля озвучки.",
        "voice_name": "Kore", "style": "СуперГолос-Которого-Нет",
    }, [("not_silent", K.audio_not_silent)], "wav"),

    ("music", {
        "type": "music", "model": "suno-v5",
        "prompt": "calm lofi instrumental beat, soft piano, 30 seconds",
        "music_style": "lofi",
    }, [("not_silent", K.audio_not_silent)], "mp3"),
]


def main():
    launched = []
    for label, body, checks, ext in JOBS:
        try:
            gid, est, resp = C.generate(body, label)
        except RuntimeError as e:
            print("STOP:", e, flush=True)
            break
        print(f"launched {label} gid={gid} est={est.get('estimated_cost_rub')} "
              f"valid={est.get('valid')} rejected={est.get('rejected')} warn={est.get('warnings')}", flush=True)
        if gid:
            launched.append((label, body, checks, ext, gid))
        time.sleep(2)

    for label, body, checks, ext, gid in launched:
        st = C.poll(gid, timeout=1500, interval=15)
        rec = {"label": label, "gid": gid, "model": body["model"], "type": body["type"],
               "requested": {k: v for k, v in body.items() if k not in ("prompt",)},
               "api_status": st.get("status"), "cost": st.get("cost"),
               "refunded": st.get("refunded"), "error_message": st.get("error_message")}
        if st.get("status") == "complete":
            path = C.download(st, f"{label}_{gid}.{ext}")
            rec["file"] = str(path) if path else None
            res = {}
            if path:
                info = K.probe_media(path)
                streams = info.get("streams", [])
                rec["probe"] = {
                    "duration_s": round(float(info.get("format", {}).get("duration") or 0), 2),
                    "size_bytes": int(info.get("format", {}).get("size") or 0),
                    "streams": [{"type": s.get("codec_type"), "codec": s.get("codec_name"),
                                 "wh": f"{s.get('width')}x{s.get('height')}" if s.get("width") else None,
                                 "sample_rate": s.get("sample_rate")} for s in streams],
                }
                for name, fn in checks:
                    try:
                        ok, ev = fn(path)
                        res[name] = {"passed": bool(ok), **ev}
                    except Exception as e:
                        res[name] = {"passed": None, "error": str(e)}
            rec["checks"] = res
        with open("results_media.jsonl", "a") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print(json.dumps(rec, ensure_ascii=False)[:700], flush=True)

    print("SPENT TOTAL:", C.spent_so_far(), flush=True)


if __name__ == "__main__":
    main()
