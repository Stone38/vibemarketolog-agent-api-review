"""Блок 1-2: доля тихого брака на изображениях.

Каждый промпт содержит только недвусмысленные, машинно-проверяемые требования.
Гипотеза: часть генераций вернётся со status=complete, нарушая явное требование,
и API не даст клиенту никакого признака этого.
"""
import json, time, sys
import client as C
import checks as K

SCEN = {
    "S1_white_bg": {
        "prompt": "product photo: exactly one plain white ceramic mug, centered, on a pure white seamless background (#FFFFFF), studio lighting. No text, no letters, no numbers, no logo, no watermark, no signature.",
        "params": {"aspect_ratio": "1:1"},
        "checks": [("border_white", lambda p: K.border_purity(p, (255, 255, 255), 0.95)),
                   ("no_text", K.no_text),
                   ("not_blank", K.not_blank),
                   ("aspect_1_1", lambda p: K.aspect_ratio(p, 1.0))],
    },
    "S2_black_bg": {
        "prompt": "product photo: exactly one white ceramic mug, centered, on a pure black seamless background (#000000), studio lighting. No text, no letters, no numbers, no logo, no watermark.",
        "params": {"aspect_ratio": "1:1"},
        "checks": [("border_black", lambda p: K.border_purity(p, (0, 0, 0), 0.95)),
                   ("no_text", K.no_text),
                   ("aspect_1_1", lambda p: K.aspect_ratio(p, 1.0))],
    },
    "S3_grayscale": {
        "prompt": "a strictly black and white grayscale photograph of a coffee cup on a wooden table, monochrome only, absolutely no color anywhere in the image. No text, no letters, no watermark.",
        "params": {"aspect_ratio": "1:1"},
        "checks": [("grayscale", K.is_grayscale),
                   ("no_text", K.no_text),
                   ("not_blank", K.not_blank)],
    },
    "S4_aspect_16_9": {
        "prompt": "minimalist flat vector illustration: a single blue circle centered on a light gray background. No text, no letters, no numbers, no watermark.",
        "params": {"aspect_ratio": "16:9"},
        "checks": [("aspect_16_9", lambda p: K.aspect_ratio(p, 16 / 9)),
                   ("no_text", K.no_text),
                   ("not_blank", K.not_blank)],
    },
    "S5_aspect_9_16": {
        "prompt": "product photo: exactly one green glass bottle, centered, on a pure white seamless background (#FFFFFF). No text, no letters, no numbers, no logo, no watermark.",
        "params": {"aspect_ratio": "9:16"},
        "checks": [("aspect_9_16", lambda p: K.aspect_ratio(p, 9 / 16)),
                   ("border_white", lambda p: K.border_purity(p, (255, 255, 255), 0.95)),
                   ("no_text", K.no_text)],
    },
}

PLAN = [("z-image", s, r) for s in SCEN for r in range(3)]
PLAN += [("nano-banana-2-lite", s, 0) for s in ("S1_white_bg", "S3_grayscale", "S4_aspect_16_9")]
PLAN += [("seedream-4.5", s, 0) for s in ("S1_white_bg", "S3_grayscale")]
PLAN += [("gpt-image-1.5", s, 0) for s in ("S1_white_bg",)]


def main():
    launched = []
    for model, scen, rep in PLAN:
        sc = SCEN[scen]
        label = f"{model}|{scen}|r{rep}"
        body = {"type": "image", "model": model, "prompt": sc["prompt"], **sc["params"]}
        try:
            gid, est, resp = C.generate(body, label)
        except RuntimeError as e:
            print("STOP:", e, flush=True)
            break
        print(f"launched {label} gid={gid} est={est.get('estimated_cost_rub')}", flush=True)
        if gid:
            launched.append((label, model, scen, rep, gid))
        time.sleep(1.5)

    print(f"--- launched {len(launched)}, polling ---", flush=True)
    results = []
    for label, model, scen, rep, gid in launched:
        st = C.poll(gid, timeout=600, interval=10)
        rec = {"label": label, "model": model, "scenario": scen, "rep": rep, "gid": gid,
               "api_status": st.get("status"), "cost": st.get("cost"),
               "refunded": st.get("refunded"), "error_message": st.get("error_message")}
        if st.get("status") == "complete":
            path = C.download(st, f"{model}_{scen}_r{rep}_{gid}.png")
            rec["file"] = str(path) if path else None
            checks = {}
            if path:
                ok, ev = K.artifact_fetchable(path)
                checks["artifact_fetchable"] = {"passed": ok, **ev}
                for name, fn in SCEN[scen]["checks"]:
                    try:
                        ok, ev = fn(path)
                        checks[name] = {"passed": bool(ok), **ev}
                    except Exception as e:
                        checks[name] = {"passed": None, "error": str(e)}
            rec["checks"] = checks
            rec["all_passed"] = all(c.get("passed") for c in checks.values() if c.get("passed") is not None)
        results.append(rec)
        print(json.dumps(rec, ensure_ascii=False)[:400], flush=True)
        with open("results_images.jsonl", "a") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    print("SPENT:", C.spent_so_far(), flush=True)


if __name__ == "__main__":
    main()
