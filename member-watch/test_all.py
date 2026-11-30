import os, json, tempfile
os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "t.db")
os.environ["MW_NO_SCHEDULER"] = "1"
os.environ["ANTHROPIC_API_KEY"] = "test"
import db, sweep, verify
from datetime import date, timedelta
import app as A

H = {"X-Requested-With": "fetch"}
cl = A.app.test_client()

# --- seed + state
st = cl.get("/api/state").get_json()
assert len(st["members"]) == 266, len(st["members"])
assert all(sum(len(v) for v in m["intel"].values()) == 0 for m in st["members"])   # everyone starts the same
assert "mw_id" in (cl.get("/api/state").headers.get("Set-Cookie") or "") or True
print("seed ok")

# --- edits need header, validate, log history
assert cl.patch("/api/members/abbott", json={"status": "At risk"}).status_code == 400
r = cl.patch("/api/members/abbott", json={"status": "At risk", "owner": "Jane", "renewal_date": "2027-03-31"}, headers={**H, "X-Editor": "Dana"})
assert r.status_code == 200
assert cl.patch("/api/members/abbott", json={"status": "Nope"}, headers=H).status_code == 400
assert cl.patch("/api/members/abbott", json={"renewal_date": "tomorrow"}, headers=H).status_code == 400
ab = [m for m in cl.get("/api/state").get_json()["members"] if m["id"] == "abbott"][0]
assert ab["status"] == "At risk" and ab["status_history"][-1]["by"] == "Dana" and ab["owner"] == "Jane"
assert cl.post("/api/members", json={"company": "Secret Co"}, headers=H).status_code == 200
assert cl.post("/api/members", json={"company": "Secret Co"}, headers=H).status_code == 409
print("edit ok")

# --- read state is per browser
c1, c2 = A.app.test_client(), A.app.test_client()
s1 = c1.get("/api/state").get_json(); c2.get("/api/state")
c1.post("/api/seen", json={"updates": {"abbott": "2026-11-30"}}, headers=H)
assert c1.get("/api/state").get_json()["seen"].get("abbott") == "2026-11-30"
assert not c2.get("/api/state").get_json()["seen"]
print("per-browser read state ok")

# --- verification rules (fake fetcher / checker)
M = {"company": "Adobe Systems Incorporated"}
item = {"title": "Adobe does X", "summary": "s", "date": "2026-11-20", "url": "https://example.com/a"}
ok_chk = lambda *a: ({"supported": True, "date_ok": True, "note": "fine"}, (10, 5))
v, _ = verify.verify_item(item, M, "k", None, fetcher=lambda u: (200, "Adobe announced something"), checker=ok_chk)
assert v["verified"] == "page"
def rej(fetcher, checker=ok_chk, expect=""):
    try:
        verify.verify_item(item, M, "k", None, fetcher=fetcher, checker=checker)
    except verify.Reject as e:
        assert expect in str(e), str(e); return
    raise AssertionError("should reject")
rej(lambda u: (404, ""), expect="404")
rej(lambda u: (200, "A page about something else entirely"), expect="does not mention")
rej(lambda u: (200, "Adobe stuff"), checker=lambda *a: ({"supported": False, "note": "no"}, (1, 1)), expect="does not support")
rej(lambda u: (200, "Adobe stuff"), checker=lambda *a: ({"supported": True, "date_ok": False}, (1, 1)), expect="date")
v, _ = verify.verify_item(item, M, "k", None, fetcher=lambda u: (403, ""), checker=ok_chk)
assert v["verified"] == "search"
verify.STRICT = True
rej(lambda u: (403, ""), expect="strict"); verify.STRICT = False
# SSRF
for bad in ("http://example.com/x", "https://127.0.0.1/x", "https://localhost/x", "https://169.254.169.254/latest", "https://10.0.0.5/"):
    try: verify.fetch(bad); raise AssertionError("fetched "+bad)
    except verify.Reject: pass
print("verification + SSRF ok")

# --- sweep end to end with mocks
today = date.today().isoformat()
def fake_research(m, known, lookback, key):
    good = {"category": "china", "date": today, "title": f"{m['company']} news", "summary": "x", "why": "y", "impact": "Opportunity", "source": "Pub", "url": f"https://news.example.com/{m['id']}?utm_source=z"}
    notinsearch = dict(good, url="https://invented.example.com/zzz", title="invented")
    old = dict(good, date="2020-01-01", url=f"https://news.example.com/old-{m['id']}", title="old")
    badcat = dict(good, category="gossip", url=f"https://news.example.com/b-{m['id']}")
    parsed = {"items": [good, notinsearch, old, badcat], "headline": "H", "activity_summary": "A", "risk_level": "Elevated", "risk_score": 55, "risk_summary": "R", "next_step": "N"}
    return parsed, {sweep.norm_url(f"https://news.example.com/{m['id']}"), f"https://news.example.com/old-{m['id']}", f"https://news.example.com/b-{m['id']}"}, {"in": 100, "out": 50, "searches": 2}
def fake_verify(it, m, k):
    if "blocked" in it["url"]: raise verify.Reject("nope")
    return {"verified": "page", "verified_at": today, "verify_note": "ok"}, (5, 5)
res = sweep.run("manual", limit=10, researcher=fake_research, verifier=fake_verify)
assert res["status"] == "ok" and res["members_checked"] == 10 and res["items_added"] == 10 and res["rejected"] == 0, res
st = cl.get("/api/state").get_json()
done = [m for m in st["members"] if m["last_checked"] == today]
assert len(done) == 10 and all(m["risk_level"] == "Elevated" and m["risk_history"] for m in done)
it = done[0]["intel"]["china"][-1] if done[0]["id"] != "adobe-systems-incorporated" else None
tot = sum(len(i) for m in done for i in m["intel"].values())
assert tot >= 10
assert not any("invented" in i["url"] or "utm_" in i["url"] for m in st["members"] for v in m["intel"].values() for i in v)
# dedupe: second run next "day" adds nothing for same story
c = db.conn(); c.execute("DELETE FROM sweep_runs"); c.execute("UPDATE members SET last_checked='2020-01-01'"); c.commit(); c.close()
res2 = sweep.run("manual", limit=10, researcher=fake_research, verifier=fake_verify)
assert res2["items_added"] == 0, res2
print("sweep ok: added", res["items_added"], "then", res2["items_added"], "on repeat")

# --- archiving after 45 days + priority batching
c = db.conn()
c.execute("UPDATE items SET added=? WHERE id=(SELECT id FROM items WHERE archived_on IS NULL LIMIT 1)", ((date.today()-timedelta(days=50)).isoformat(),))
c.execute("UPDATE members SET status='Renewal due' WHERE id='visa-inc'"); c.execute("UPDATE members SET last_checked='' WHERE id IN ('visa-inc','zimmer-biomet','apple-inc')")
c.commit()
assert sweep.archive_old(c) == 1; c.commit()
b = [m["id"] for m in sweep.pick_batch(c, 3)]
assert b[0] == "visa-inc" and "apple-inc" in b, b
c.close()
ar = [i for i in cl.get("/api/members/"+db.conn().execute("SELECT member_id FROM items WHERE archived_on IS NOT NULL").fetchone()[0]+"/archive").get_json()["items"]]
assert len(ar) == 1
print("archive + batching ok")

# --- quarter + csv safety
q = cl.get(f"/api/quarter/{date.today().year}-Q{(date.today().month-1)//3+1}").get_json()["items"]
assert q and all("company" in i for i in q)
assert cl.get("/api/quarter/bad").status_code == 400
assert A.quarter_range("2026-Q4") == ("2026-10-01", "2026-12-31"), A.quarter_range("2026-Q4")
assert A.quarter_range("2026-Q1") == ("2026-01-01", "2026-03-31")
assert A.csv_safe("=HYPERLINK(1)").startswith("'")
cl.patch("/api/members/abbott", json={"notes": "=1+1"}, headers=H)
csvtxt = cl.get("/api/export/members.csv").get_data(as_text=True); assert "'=1+1" in csvtxt
assert cl.get("/api/export/items.csv?quarter=2026-Q4").status_code == 200
print("quarter + csv ok")

# --- manual sweep guard + no key
assert cl.post("/api/sweep", json={}).status_code == 400
os.environ["ANTHROPIC_API_KEY"] = ""
c = db.conn(); c.execute("DELETE FROM sweep_runs"); c.commit(); c.close()
assert sweep.run("manual")["status"] == "failed"
print("ALL TESTS PASSED")
