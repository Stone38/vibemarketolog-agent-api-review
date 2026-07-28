"""Клиент Agent API Вайб-Маркетолога с жёстким бюджетным потолком.

Каждая платная операция проходит: estimate (free) -> сверка цены -> guard -> generate.
Всё пишется в ledger.jsonl, чтобы прогон был воспроизводим и потраченное — доказуемо.
"""
import json, os, time, hashlib, pathlib, urllib.request, urllib.error

BASE = os.environ["VIBEMARKETOLOG_API_BASE"]
TOKEN = os.environ["VIBEMARKETOLOG_API_TOKEN"]
ROOT = pathlib.Path(__file__).parent
ART = ROOT / "artifacts"; ART.mkdir(exist_ok=True)
LEDGER = ROOT / "ledger.jsonl"

BUDGET_RUB = float(os.environ.get("VIBE_BUDGET", "280"))


def _req(method, path, body=None, timeout=60, base=BASE):
    url = f"{base}{path}"
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {TOKEN}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    })
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, {"raw": raw[:500]}


def ledger(rec):
    rec["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    with LEDGER.open("a") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def spent_so_far():
    if not LEDGER.exists():
        return 0.0
    total = 0.0
    for line in LEDGER.read_text().splitlines():
        try:
            r = json.loads(line)
        except Exception:
            continue
        if r.get("kind") == "charge":
            total += float(r.get("cost") or 0)
    return total


def me():
    return _req("GET", "/me")[1]


def estimate(body):
    return _req("POST", "/generate/estimate", {**body, "strict": True})[1]


def generate(body, label):
    """estimate -> guard -> generate. Возвращает (generation_id, est, resp)."""
    est = estimate(body)
    price = float(est.get("estimated_cost_rub") or 0)
    used = spent_so_far()
    if used + price > BUDGET_RUB:
        raise RuntimeError(f"BUDGET STOP: потрачено {used}, запрос {price}, потолок {BUDGET_RUB}")
    if not est.get("valid"):
        ledger({"kind": "estimate_invalid", "label": label, "body": body, "est": est})
        return None, est, None

    key = hashlib.sha256(json.dumps([label, body], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:32]
    status, resp = _req("POST", "/generate", {**body, "idempotency_key": key})
    gid = resp.get("generation_id")
    cost = float(resp.get("cost") or 0)
    ledger({"kind": "charge" if not resp.get("replayed") else "replay", "label": label,
            "model": body.get("model"), "type": body.get("type"), "gid": gid,
            "estimated": price, "cost": cost, "http": status,
            "balance_after": resp.get("balance_after"), "body": body, "resp": resp})
    if price and cost and abs(price - cost) > 0.01:
        ledger({"kind": "price_mismatch", "label": label, "estimated": price, "charged": cost})
    return gid, est, resp


def poll(gid, timeout=900, interval=12):
    t0 = time.time()
    last = None
    while time.time() - t0 < timeout:
        _, st = _req("GET", f"/generation/{gid}/status")
        last = st
        if st.get("status") in ("complete", "error"):
            ledger({"kind": "status", "gid": gid, "status": st.get("status"),
                    "cost": st.get("cost"), "refunded": st.get("refunded"),
                    "error_message": st.get("error_message"),
                    "waited_s": round(time.time() - t0)})
            return st
        time.sleep(interval)
    ledger({"kind": "status_timeout", "gid": gid, "last": last})
    return last


def download(st, name):
    url = st.get("display_url") or (st.get("result_urls") or [None])[0] or st.get("result_url")
    if not url:
        return None
    path = ART / name
    try:
        with urllib.request.urlopen(url, timeout=180) as r, path.open("wb") as f:
            f.write(r.read())
        return path
    except Exception as e:
        ledger({"kind": "download_fail", "name": name, "err": str(e)})
        return None
