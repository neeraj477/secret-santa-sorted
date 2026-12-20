import datetime as dt
import json
import random

import app
import draw


def test_draw_respects_rules_many_times():
    ids = [f"p{i}" for i in range(8)]
    excl = [("p0", "p1"), ("p2", "p3"), ("p4", "p5")]
    for seed in range(300):
        a, problems = draw.draw(ids, excl, random.Random(seed))
        assert a and not problems
        assert draw.is_valid(a, ids, excl)


def test_impossible_draw_is_reported():
    ids = ["a", "b", "c"]
    a, problems = draw.draw(ids, [("a", "b"), ("a", "c")])
    assert a is None and "a is excluded from everyone." in problems[0]
    # Couple-heavy case with no derangement: a,b,c all mutually excluded except one edge
    a, problems = draw.draw(["a", "b", "c", "d"], [("a", "b"), ("a", "c"), ("b", "c")])
    assert a is None and problems


def test_dropout_changes_few_and_stays_valid():
    ids = [f"p{i}" for i in range(10)]
    excl = [("p0", "p1"), ("p2", "p3")]
    for seed in range(300):
        rng = random.Random(seed)
        a, _ = draw.draw(ids, excl, rng)
        leaver = ids[seed % 10]
        new, changed, method = draw.repair_after_dropout(a, leaver, ids, excl, rng)
        rest = [i for i in ids if i != leaver]
        assert draw.is_valid(new, rest, excl)
        untouched = [g for g in rest if g not in changed]
        assert all(new[g] == a[g] for g in untouched)
        if method != "redraw":
            assert len(changed) <= 2


def call(method, path, body=None, **q):
    ev = {"requestContext": {"http": {"method": method}}, "rawPath": path, "queryStringParameters": q, "body": json.dumps(body or {})}
    r = app.handler(ev)
    return r["statusCode"], json.loads(r["body"])


def test_full_flow():
    s, g = call("POST", "/groups", {"name": "Office Santa", "budget": 500, "date": (app.today_ist() + dt.timedelta(days=10)).isoformat(), "organizerName": "Neeraj", "organizerCity": "Ranchi"})
    assert s == 201
    gid, admin = g["groupId"], g["adminToken"]
    tokens = {"Neeraj": g["memberToken"]}
    for n, c in [("Simran", "Patna"), ("Aman", "Ranchi"), ("Riya", "Delhi"), ("Kabir", "Pune")]:
        s, r = call("POST", f"/groups/{gid}/join", {"name": n, "city": c, "wishlist": ["woollen socks"]})
        assert s == 201
        tokens[n] = r["memberToken"]
    s, r = call("POST", f"/groups/{gid}/join", {"name": "simran"})
    assert s == 409
    s, v = call("GET", f"/groups/{gid}/admin", t=admin)
    ids = {m["name"]: m["id"] for m in v["members"]}
    s, v = call("POST", f"/groups/{gid}/admin/exclusions", {"a": ids["Aman"], "b": ids["Riya"]}, t=admin)
    assert s == 200 and len(v["exclusions"]) == 1
    assert call("GET", f"/groups/{gid}/admin", t="wrong")[0] == 403
    s, v = call("POST", f"/groups/{gid}/admin/draw", t=admin)
    assert s == 200 and v["drawn"]
    assert "assignment" not in json.dumps(v)  # organiser never sees pairs

    seen = {}
    for n, tok in tokens.items():
        s, me = call("GET", f"/groups/{gid}/me", m=tok)
        assert s == 200 and me["giftee"]["name"] != n
        seen[n] = me["giftee"]["name"]
    assert sorted(seen.values()) == sorted(tokens)
    assert seen["Aman"] != "Riya" and seen["Riya"] != "Aman"

    # anonymous question + answer
    santa_of_simran = next(n for n, r in seen.items() if r == "Simran")
    call("POST", f"/groups/{gid}/me/ask", {"text": "What's your shoe size?"}, m=tokens[santa_of_simran])
    s, me = call("GET", f"/groups/{gid}/me", m=tokens["Simran"])
    assert me["askedOfMe"][0]["text"] == "What's your shoe size?"
    call("POST", f"/groups/{gid}/me/answer", {"id": me["askedOfMe"][0]["id"], "text": "UK 5"}, m=tokens["Simran"])
    s, me = call("GET", f"/groups/{gid}/me", m=tokens[santa_of_simran])
    assert me["askedByMe"][0]["answer"] == "UK 5"

    # late dropout
    s, v = call("POST", f"/groups/{gid}/admin/remove/{ids['Kabir']}", t=admin)
    assert s == 200 and len(v["members"]) == 4
    del tokens["Kabir"]
    after = {}
    for n, tok in tokens.items():
        s, me = call("GET", f"/groups/{gid}/me", m=tok)
        after[n] = me["giftee"]["name"]
    assert sorted(after.values()) == sorted(tokens)
    changed = [n for n in tokens if after[n] != seen[n]]
    assert 1 <= len(changed) <= 2 or "redrawn" in v["log"][-1]["text"]


def test_ship_by_advice():
    today = dt.date(2026, 12, 20)
    g = lambda d: {"date": d}
    m = lambda c: {"city": c}
    # plenty of time, different cities -> post by exchange - 5 days
    r = app.ship_by(g("2026-12-31"), m("Ranchi"), m("Pune"), today)
    assert r["delivery"] == "post_by" and r["shipBy"] == "2026-12-26"
    # normal post-by date already passed, exchange still ahead -> late, never a date in the past
    r = app.ship_by(g("2026-12-22"), m("Ranchi"), m("Pune"), today)
    assert r["delivery"] == "late" and r["shipBy"] is None
    # same city (case/space-insensitive)
    assert app.ship_by(g("2026-12-22"), m(" ranchi"), m("Ranchi "), today)["delivery"] == "same_city"
    # a missing city means we can't advise a date
    assert app.ship_by(g("2026-12-31"), m("Ranchi"), m(""), today)["delivery"] == "unknown_city"
    assert app.ship_by(g("2026-12-31"), m(""), m(""), today)["delivery"] == "unknown_city"
    # exchange already happened
    assert app.ship_by(g("2026-12-19"), m("Ranchi"), m("Pune"), today)["delivery"] == "over"


def test_past_exchange_date_rejected():
    past = (app.today_ist() - dt.timedelta(days=1)).isoformat()
    s, r = call("POST", "/groups", {"name": "G", "organizerName": "A", "date": past})
    assert s == 400 and "passed" in r["error"]


def test_concurrent_join_is_retried_not_failed(monkeypatch):
    """Bug 2: a join that races another write used to fail with 409."""
    d = (app.today_ist() + dt.timedelta(days=10)).isoformat()
    s, g = call("POST", "/groups", {"name": "Race", "organizerName": "A", "date": d})
    gid = g["groupId"]
    real_load = app.load
    state = {"raced": False}

    def racing_load(group_id):
        grp = real_load(group_id)
        if not state["raced"]:
            state["raced"] = True
            # someone else joins between our read and our write
            call("POST", f"/groups/{gid}/join", {"name": "Sneaky"})
        return grp

    monkeypatch.setattr(app, "load", racing_load)
    s, r = call("POST", f"/groups/{gid}/join", {"name": "Late"})
    monkeypatch.setattr(app, "load", real_load)
    assert s == 201, r
    names = call("GET", f"/groups/{gid}/public")[1]["members"]
    assert sorted(names) == ["A", "Late", "Sneaky"]  # nobody lost, nobody overwritten


def test_many_simultaneous_joins():
    import concurrent.futures as cf
    d = (app.today_ist() + dt.timedelta(days=10)).isoformat()
    gid = call("POST", "/groups", {"name": "Crowd", "organizerName": "A", "date": d})[1]["groupId"]
    with cf.ThreadPoolExecutor(20) as ex:
        res = list(ex.map(lambda i: call("POST", f"/groups/{gid}/join", {"name": f"F{i}"})[0], range(30)))
    assert res.count(201) == 30
    assert len(call("GET", f"/groups/{gid}/public")[1]["members"]) == 31


def _spread(ids, excl, n, seed):
    import collections, itertools
    al = draw.allowed_map(ids, excl)
    valid = [p for p in itertools.permutations(ids) if all(p[i] in al[ids[i]] for i in range(len(ids)))]
    rng = random.Random(seed)
    c = collections.Counter()
    for _ in range(n):
        a = draw.draw(ids, excl, rng)[0]
        c[tuple(a[g] for g in ids)] += 1
    assert set(c) <= set(valid)
    return len(valid), c


def test_draw_is_fair_no_rules():
    """Bug 3: some draws used to come up ~40% more often than others."""
    total, c = _spread(list("ABCD"), [], 45000, 3)
    assert len(c) == total == 9
    expected = 45000 / total
    assert max(c.values()) / min(c.values()) < 1.08
    assert all(abs(v - expected) / expected < 0.05 for v in c.values())


def test_draw_is_fair_with_couples():
    ids = ["N", "S", "A", "R", "K", "I"]
    total, c = _spread(ids, [("A", "R"), ("K", "I")], 116 * 400, 5)
    assert len(c) == total == 116  # every valid draw can happen
    assert max(c.values()) / min(c.values()) < 1.6  # was 1.9x; uniform noise at ~400/draw stays well below


def test_heavily_constrained_still_valid():
    # Force the fallback path: only one valid draw exists
    ids = list("ABCDE")
    al_target = {"A": "B", "B": "C", "C": "D", "D": "E", "E": "A"}
    excl = [(g, r) for g in ids for r in ids if g != r and al_target[g] != r and al_target[r] != g]
    a, problems = draw.draw(ids, excl, random.Random(0))
    assert not problems and draw.is_valid(a, ids, excl)
