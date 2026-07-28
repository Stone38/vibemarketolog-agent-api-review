"""Добор оплаченных, но необработанных генераций: берём gid из ledger, а не платим заново.

Плюс количественная оценка: не только "прошло/не прошло", но и фактическое отклонение
(реальный цвет фона против затребованного) — чтобы вывод был измеримым, а не бинарным.
"""
import json, pathlib, sys
import numpy as np
from PIL import Image
import client as C
import checks as K
from run_images import SCEN

ROOT = pathlib.Path(__file__).parent


def bg_median(path, band=24):
    a = np.asarray(Image.open(path).convert("RGB")).astype(np.int16)
    h, w, _ = a.shape
    band = min(band, h // 4, w // 4)
    frame = np.concatenate([a[:band].reshape(-1, 3), a[-band:].reshape(-1, 3),
                            a[:, :band].reshape(-1, 3), a[:, -band:].reshape(-1, 3)])
    return [int(x) for x in np.median(frame, axis=0)]


def main():
    done = set()
    rp = ROOT / "results_images.jsonl"
    if rp.exists():
        done = {json.loads(l)["gid"] for l in rp.read_text().splitlines() if l.strip()}

    pending = []
    for line in (ROOT / "ledger.jsonl").read_text().splitlines():
        r = json.loads(line)
        if r.get("kind") == "charge" and r.get("gid") and r["gid"] not in done and r.get("type") == "image":
            pending.append(r)
    print(f"добираем {len(pending)} оплаченных генераций", flush=True)

    for r in pending:
        gid, label = r["gid"], r["label"]
        model, scen, rep = label.split("|")[0], label.split("|")[1], label.split("|")[2]
        st = C.poll(gid, timeout=600, interval=8)
        rec = {"label": label, "model": model, "scenario": scen, "rep": rep, "gid": gid,
               "api_status": st.get("status"), "cost": st.get("cost"),
               "refunded": st.get("refunded"), "error_message": st.get("error_message")}
        if st.get("status") == "complete":
            path = C.download(st, f"{model}_{scen}_{rep}_{gid}.png")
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
                rec["bg_median_rgb"] = bg_median(path)
            rec["checks"] = checks
            rec["all_passed"] = all(c.get("passed") for c in checks.values() if c.get("passed") is not None)
        with (ROOT / "results_images.jsonl").open("a") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print(f"{label:44s} {rec['api_status']:9s} -> {'OK' if rec.get('all_passed') else 'FAIL'}", flush=True)

    # дообогащаем ранее собранные записи фактическим цветом фона
    rows = [json.loads(l) for l in (ROOT / "results_images.jsonl").read_text().splitlines() if l.strip()]
    for rec in rows:
        if rec.get("file") and "bg_median_rgb" not in rec:
            p = pathlib.Path(rec["file"])
            if p.exists():
                rec["bg_median_rgb"] = bg_median(p)
    with (ROOT / "results_images.jsonl").open("w") as f:
        for rec in rows:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print("готово:", len(rows), "записей", flush=True)


if __name__ == "__main__":
    main()
