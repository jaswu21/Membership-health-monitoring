"""USCBC Member Watch: web app (no login) + built-in daily scheduler."""
import csv
import io
import json
import os
import re
import threading
import time
import uuid
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from flask import Flask, Response, jsonify, request, send_from_directory

import db
import sweep

app = Flask(__name__, static_folder="static", static_url_path="/static")
db.init()

SWEEP_TZ = os.environ.get("SWEEP_TZ", "America/New_York")
SWEEP_TIME = os.environ.get("SWEEP_TIME", "06:30")          # local time the daily update starts
SCHEDULER = os.environ.get("SCHEDULER", "1") == "1"
MANUAL_COOLDOWN_MIN = int(os.environ.get("MANUAL_COOLDOWN_MIN", "10"))
MANUAL_MAX_MEMBERS = int(os.environ.get("MANUAL_MAX_MEMBERS", "300"))
ID_COOKIE = "mw_id"


# ------------------------------------------------------------------ helpers
def viewer_id():
    """Anonymous per-browser id, used only to remember what each browser has already read."""
    vid = request.cookies.get(ID_COOKIE, "")
    if not re.fullmatch(r"[0-9a-f]{32}", vid):
        vid = uuid.uuid4().hex
        request.environ["new_viewer"] = vid
    return vid


@app.after_request
def after(resp):
    new = request.environ.get("new_viewer")
    if new:
        resp.set_cookie(ID_COOKIE, new, max_age=60 * 60 * 24 * 730, httponly=True, samesite="Lax",
                        secure=request.is_secure or request.headers.get("X-Forwarded-Proto") == "https")
    if request.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    return resp


def editor():
    return re.sub(r"\s+", " ", request.headers.get("X-Editor", "")).strip()[:60] or "Staff"


def need_xhr():
    if request.headers.get("X-Requested-With") != "fetch":
        return jsonify(error="bad request"), 400
    return None


def item_dict(r):
    return {k: r[k] for k in ("id", "category", "added", "date", "title", "summary", "why", "impact", "source", "url",
                              "verified", "verified_at", "verify_note", "archived_on")}


def member_dict(r, intel):
    d = {k: r[k] for k in r.keys() if k not in ("risk_history", "status_history")}
    d["risk_history"] = json.loads(r["risk_history"] or "[]")
    d["status_history"] = json.loads(r["status_history"] or "[]")
    d["intel"] = intel
    return d


# ------------------------------------------------------------------ pages and state
@app.get("/")
def index():
    return send_from_directory("static", "index.html")


@app.get("/healthz")
def healthz():
    return "ok"


@app.get("/api/state")
def state():
    vid = viewer_id()
    c = db.conn()
    intel = {}
    for r in c.execute("SELECT * FROM items WHERE archived_on IS NULL ORDER BY added DESC, date DESC"):
        intel.setdefault(r["member_id"], {k: [] for k in db.CATEGORIES})[r["category"]].append(item_dict(r))
    empty = {k: [] for k in db.CATEGORIES}
    members = [member_dict(r, intel.get(r["id"], empty)) for r in c.execute("SELECT * FROM members ORDER BY company")]
    seen = {r["member_id"]: r["seen_date"] for r in c.execute("SELECT member_id, seen_date FROM user_seen WHERE user_id=?", (vid,))}
    last = c.execute("SELECT * FROM sweep_runs ORDER BY run_date DESC LIMIT 1").fetchone()
    c.close()
    return jsonify(members=members, seen=seen, sweep=dict(last) if last else None,
                   sweep_time=SWEEP_TIME, sweep_tz=SWEEP_TZ, running=sweep.running)


@app.post("/api/seen")
def mark_seen():
    bad = need_xhr()
    if bad:
        return bad
    vid = viewer_id()
    upd = (request.get_json(silent=True) or {}).get("updates") or {}
    c = db.conn()
    for mid, d in list(upd.items())[:600]:
        if d != "" and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(d)):
            continue
        c.execute("INSERT INTO user_seen (user_id, member_id, seen_date) VALUES (?,?,?) "
                  "ON CONFLICT(user_id, member_id) DO UPDATE SET seen_date=excluded.seen_date", (vid, str(mid)[:100], d))
    c.commit()
    c.close()
    return jsonify(ok=True)


# ------------------------------------------------------------------ editing members (team fields only)
@app.patch("/api/members/<mid>")
def edit_member(mid):
    bad = need_xhr()
    if bad:
        return bad
    body = request.get_json(silent=True) or {}
    c = db.conn()
    m = c.execute("SELECT * FROM members WHERE id=?", (mid,)).fetchone()
    if not m:
        c.close()
        return jsonify(error="not found"), 404
    sets, vals = [], []
    for f, n in (("owner", 120), ("board_rep", 160), ("sector", 80), ("notes", 4000)):
        if f in body:
            sets.append(f"{f}=?")
            vals.append(str(body[f] or "").strip()[:n] if f != "notes" else str(body[f] or "")[:n])
    if "renewal_date" in body:
        rd = str(body["renewal_date"] or "")
        if rd and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", rd):
            c.close()
            return jsonify(error="renewal_date must be YYYY-MM-DD"), 400
        sets.append("renewal_date=?")
        vals.append(rd)
    if "status" in body and body["status"] != m["status"]:
        if body["status"] not in db.STATUSES:
            c.close()
            return jsonify(error="unknown status"), 400
        hist = json.loads(m["status_history"] or "[]")
        hist.append({"date": db.today(), "from": m["status"], "to": body["status"], "by": editor()})
        sets += ["status=?", "status_changed=?", "status_history=?"]
        vals += [body["status"], db.today(), json.dumps(hist[-50:])]
    sets += ["updated_at=?", "updated_by=?"]
    vals += [datetime.now().isoformat(timespec="seconds"), editor()]
    c.execute(f"UPDATE members SET {', '.join(sets)} WHERE id=?", vals + [mid])
    c.commit()
    c.close()
    return jsonify(ok=True)


@app.post("/api/members")
def add_member():
    bad = need_xhr()
    if bad:
        return bad
    body = request.get_json(silent=True) or {}
    name = re.sub(r"\s+", " ", str(body.get("company", ""))).strip()[:160]
    if not name:
        return jsonify(error="company name required"), 400
    status = body.get("status") if body.get("status") in db.STATUSES else "Active"
    mid = db.slug(name)
    c = db.conn()
    if c.execute("SELECT 1 FROM members WHERE id=?", (mid,)).fetchone():
        c.close()
        return jsonify(error="That company is already on the roster."), 409
    c.execute("INSERT INTO members (id, company, status, owner, status_changed, updated_at, updated_by) VALUES (?,?,?,?,?,?,?)",
              (mid, name, status, str(body.get("owner", ""))[:120], db.today(), datetime.now().isoformat(timespec="seconds"), editor()))
    c.commit()
    c.close()
    return jsonify(ok=True, id=mid)


# ------------------------------------------------------------------ archive and quarterly review
@app.post("/api/items/<iid>/archive")
def archive_item(iid):
    bad = need_xhr()
    if bad:
        return bad
    c = db.conn()
    n = c.execute("UPDATE items SET archived_on=? WHERE id=? AND archived_on IS NULL", (db.today(), iid)).rowcount
    c.commit()
    c.close()
    return jsonify(ok=bool(n))


@app.get("/api/members/<mid>/archive")
def member_archive(mid):
    c = db.conn()
    rows = [item_dict(r) for r in c.execute(
        "SELECT * FROM items WHERE member_id=? AND archived_on IS NOT NULL ORDER BY date DESC", (mid,))]
    c.close()
    return jsonify(items=rows)


def quarter_range(q):
    m = re.fullmatch(r"(\d{4})-Q([1-4])", q or "")
    if not m:
        return None
    y, n = int(m.group(1)), int(m.group(2))
    start = date(y, 3 * n - 2, 1)
    end = date(y + (n == 4), (3 * n + 1 - 1) % 12 + 1, 1) - timedelta(days=1)
    return start.isoformat(), end.isoformat()


@app.get("/api/quarter/<q>")
def quarter(q):
    rng = quarter_range(q)
    if not rng:
        return jsonify(error="quarter must look like 2026-Q4"), 400
    c = db.conn()
    rows = []
    for r in c.execute("""SELECT i.*, m.company FROM items i JOIN members m ON m.id=i.member_id
                          WHERE i.date >= ? AND i.date <= ? ORDER BY i.date""", rng):
        d = item_dict(r)
        d["member_id"], d["company"] = r["member_id"], r["company"]
        rows.append(d)
    c.close()
    return jsonify(items=rows)


# ------------------------------------------------------------------ exports (formula-safe CSV)
def csv_safe(v):
    v = "" if v is None else str(v)
    return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def csv_response(name, header, rows):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    for r in rows:
        w.writerow([csv_safe(x) for x in r])
    return Response("﻿" + buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/api/export/members.csv")
def export_members():
    cols = ["company", "status", "owner", "renewal_date", "board_rep", "sector", "risk_level", "headline", "risk_summary",
            "next_step", "last_checked", "status_changed", "notes"]
    c = db.conn()
    rows = [[r[k] for k in cols] for r in c.execute("SELECT * FROM members ORDER BY company")]
    c.close()
    return csv_response(f"uscbc-members-{db.today()}.csv", cols, rows)


@app.get("/api/export/items.csv")
def export_items():
    q = request.args.get("quarter", "")
    rng = quarter_range(q)
    c = db.conn()
    sql = "SELECT m.company, i.category, i.impact, i.date, i.added, i.archived_on, i.title, i.summary, i.why, i.source, i.url, i.verified FROM items i JOIN members m ON m.id=i.member_id"
    args = ()
    if rng:
        sql += " WHERE i.date >= ? AND i.date <= ?"
        args = rng
    rows = [list(r) for r in c.execute(sql + " ORDER BY m.company, i.date", args)]
    c.close()
    return csv_response(f"uscbc-items-{q or 'all'}.csv",
                        ["company", "category", "impact", "date", "added", "archived_on", "title", "summary", "why", "source", "url", "verified"],
                        rows)


# ------------------------------------------------------------------ daily update controls
@app.post("/api/sweep")
def sweep_now():
    bad = need_xhr()
    if bad:
        return bad
    if sweep.running:
        return jsonify(error="An update is already running."), 409
    c = db.conn()
    last = c.execute("SELECT started_at, trigger FROM sweep_runs ORDER BY started_at DESC LIMIT 1").fetchone()
    c.close()
    if last and last["trigger"] == "manual":
        try:
            ago = datetime.now() - datetime.fromisoformat(last["started_at"])
            if ago < timedelta(minutes=MANUAL_COOLDOWN_MIN):
                return jsonify(error=f"Please wait {MANUAL_COOLDOWN_MIN} minutes between manual updates."), 429
        except ValueError:
            pass
    limit = min(int((request.get_json(silent=True) or {}).get("limit") or sweep.DAILY_BATCH), MANUAL_MAX_MEMBERS)
    threading.Thread(target=sweep.run, args=("manual", limit), daemon=True).start()
    return jsonify(ok=True, limit=limit)


def scheduler_loop():
    tz = ZoneInfo(SWEEP_TZ)
    hh, mm = (int(x) for x in SWEEP_TIME.split(":"))
    while True:
        try:
            now = datetime.now(tz)
            if (now.hour, now.minute) >= (hh, mm) and not sweep.running:
                c = db.conn()
                done = c.execute("SELECT 1 FROM sweep_runs WHERE run_date=?", (now.date().isoformat(),)).fetchone()
                c.close()
                if not done and os.environ.get("ANTHROPIC_API_KEY"):
                    sweep.run("schedule")
        except Exception as e:  # never let the loop die
            print("scheduler error:", e, flush=True)
        time.sleep(60)


if SCHEDULER and not os.environ.get("MW_NO_SCHEDULER"):
    threading.Thread(target=scheduler_loop, daemon=True).start()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
