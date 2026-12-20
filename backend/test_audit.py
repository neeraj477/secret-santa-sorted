"""Regression tests for the engineering audit (README: "Engineering audit").
Each test name carries the audit ID it covers."""
import datetime as dt
import json

import pytest

import app


def call(meth, path, body=None, headers=None, raw=None, **q):
    ev = {
        "requestContext": {"http": {"method": meth}},
        "rawPath": path,
        "queryStringParameters": q,
        "headers": headers or {},
        "body": raw if raw is not None else json.dumps(body if body is not None else {}),
    }
    r = app.handler(ev)
    return r["statusCode"], json.loads(r["body"]), r["headers"]


SOON = (app.today_ist() + dt.timedelta(days=10)).isoformat()


def group(key=None, **kw):
    b = {"name": "G", "organizerName": "Org", "organizerCity": "Ranchi", "date": SOON, "budget": 500}
    b.update(kw)
    s, r, _ = call("POST", "/groups", b, headers={"Idempotency-Key": key} if key else None)
    assert s == 201, r
    return r


def drawn_group(n=5):
    g = group()
    gid, adm = g["groupId"], g["adminToken"]
    toks = {"Org": g["memberToken"]}
    for i in range(n - 1):
        toks[f"P{i}"] = call("POST", f"/groups/{gid}/join", {"name": f"P{i}"})[1]["memberToken"]
    assert call("POST", f"/groups/{gid}/admin/draw", t=adm)[0] == 200
    return gid, adm, toks


# ---- Idempotency ----

def test_I1_create_retry_returns_same_group():
    a = group(key="create-key-0001")
    b = group(key="create-key-0001")
    assert a == b
    c = group(key="create-key-0002")
    assert c["groupId"] != a["groupId"]


def test_I2_join_retry_returns_same_member():
    g = group()
    gid = g["groupId"]
    k = {"Idempotency-Key": "join-key-00001"}
    s1, r1, _ = call("POST", f"/groups/{gid}/join", {"name": "Simran"}, headers=k)
    s2, r2, _ = call("POST", f"/groups/{gid}/join", {"name": "Simran"}, headers=k)
    assert (s1, s2) == (201, 201) and r1 == r2
    assert call("GET", f"/groups/{gid}/public")[1]["members"] == ["Org", "Simran"]


def test_I3_join_retry_after_draw_still_replays():
    g = group()
    gid, adm = g["groupId"], g["adminToken"]
    k = {"Idempotency-Key": "join-key-00002"}
    r1 = call("POST", f"/groups/{gid}/join", {"name": "A"}, headers=k)[1]
    call("POST", f"/groups/{gid}/join", {"name": "B"})
    call("POST", f"/groups/{gid}/admin/draw", t=adm)
    s, r2, _ = call("POST", f"/groups/{gid}/join", {"name": "A"}, headers=k)
    assert s == 201 and r2 == r1


def test_I4_draw_retry_does_not_redraw():
    gid, adm, toks = drawn_group()
    before = {n: call("GET", f"/groups/{gid}/me", m=t)[1]["giftee"]["name"] for n, t in toks.items()}
    s, _, _ = call("POST", f"/groups/{gid}/admin/draw", t=adm)
    after = {n: call("GET", f"/groups/{gid}/me", m=t)[1]["giftee"]["name"] for n, t in toks.items()}
    assert s == 200 and before == after


def test_I5_remove_retry_is_ok():
    gid, adm, toks = drawn_group()
    mid = [m for m in call("GET", f"/groups/{gid}/admin", t=adm)[1]["members"] if m["name"] == "P3"][0]["id"]
    assert call("POST", f"/groups/{gid}/admin/remove/{mid}", t=adm)[0] == 200
    s, r, _ = call("POST", f"/groups/{gid}/admin/remove/{mid}", t=adm)
    assert s == 200 and len(r["members"]) == 4


def test_I6_ask_retry_stores_one_question():
    gid, adm, toks = drawn_group()
    k = {"Idempotency-Key": "ask-key-000001"}
    for _ in range(3):
        call("POST", f"/groups/{gid}/me/ask", {"text": "Size?"}, headers=k, m=toks["P0"])
    assert len(call("GET", f"/groups/{gid}/me", m=toks["P0"])[1]["askedByMe"]) == 1


def test_I7_noop_update_does_not_write(monkeypatch):
    gid, adm, toks = drawn_group()
    writes = []
    real = app.save
    monkeypatch.setattr(app, "save", lambda g, new=False: (writes.append(1), real(g, new)))
    me = call("GET", f"/groups/{gid}/me", m=toks["P0"])[1]["me"]
    call("POST", f"/groups/{gid}/me/update", {"city": me["city"], "wishlist": me["wishlist"]}, m=toks["P0"])
    assert writes == []


def test_I8_rule_add_and_remove_are_idempotent():
    g = group()
    gid, adm = g["groupId"], g["adminToken"]
    for n in "AB":
        call("POST", f"/groups/{gid}/join", {"name": n})
    ids = {m["name"]: m["id"] for m in call("GET", f"/groups/{gid}/admin", t=adm)[1]["members"]}
    for _ in range(3):
        r = call("POST", f"/groups/{gid}/admin/exclusions", {"a": ids["A"], "b": ids["B"]}, t=adm)[1]
    assert len(r["exclusions"]) == 1
    logs = [l["text"] for l in r["log"] if "won't draw" in l["text"]]
    assert len(logs) == 1


def test_I9_bad_idempotency_key_rejected():
    s, _, _ = call("POST", "/groups", {"name": "G", "organizerName": "O", "date": SOON}, headers={"Idempotency-Key": "x y"})
    assert s == 400


# ---- Input validation ----

def test_V1_wishlist_as_text_is_split_by_lines_not_letters():
    g = group(wishlist="socks\nbook")
    me = call("GET", f"/groups/{g['groupId']}/me", m=g["memberToken"])[1]["me"]
    assert me["wishlist"] == ["socks", "book"]


def test_V2_wishlist_duplicates_removed():
    g = group(wishlist=["Socks", "socks", " Socks "])
    assert call("GET", f"/groups/{g['groupId']}/me", m=g["memberToken"])[1]["me"]["wishlist"] == ["Socks"]


def test_V3_decimal_budget_accepted_and_rounded():
    g = group(budget="499.6")
    assert call("GET", f"/groups/{g['groupId']}/public")[1]["budget"] == 500


@pytest.mark.parametrize("bad", ["-5", "abc", "1e9", True, "nan"])
def test_V4_bad_budget_rejected(bad):
    s, _, _ = call("POST", "/groups", {"name": "G", "organizerName": "O", "date": SOON, "budget": bad})
    assert s == 400


def test_V5_far_future_date_rejected():
    s, r, _ = call("POST", "/groups", {"name": "G", "organizerName": "O", "date": "9999-12-31"})
    assert s == 400


@pytest.mark.parametrize("raw", ["[1,2]", "null", "42", '"text"'])
def test_V6_non_object_body_is_400_not_crash(raw):
    assert call("POST", "/groups", raw=raw)[0] == 400


def test_V7_non_text_fields_rejected():
    s, _, _ = call("POST", "/groups", {"name": {"x": 1}, "organizerName": "O", "date": SOON})
    assert s == 400


def test_V8_invisible_character_lookalike_names_blocked():
    g = group()
    gid = g["groupId"]
    call("POST", f"/groups/{gid}/join", {"name": "Simran"})
    assert call("POST", f"/groups/{gid}/join", {"name": "Sim\u200bran"})[0] == 409
    assert call("POST", f"/groups/{gid}/join", {"name": "ＳＩＭＲＡＮ"})[0] == 409  # full-width letters


def test_V9_control_characters_stripped():
    g = group(organizerName="Ne\x07er\u202eaj")
    assert call("GET", f"/groups/{g['groupId']}/public")[1]["members"] == ["Neeraj"]


def test_V10_empty_answer_rejected():
    gid, adm, toks = drawn_group()
    call("POST", f"/groups/{gid}/me/ask", {"text": "Size?"}, m=toks["P0"])
    # find who P0 asked and answer as them with empty text
    for t in toks.values():
        me = call("GET", f"/groups/{gid}/me", m=t)[1]
        if me["askedOfMe"]:
            assert call("POST", f"/groups/{gid}/me/answer", {"id": me["askedOfMe"][0]["id"], "text": "  "}, m=t)[0] == 400
            return
    raise AssertionError("question not delivered")


def test_V11_malformed_ids_are_404():
    assert call("GET", "/groups/..%2f..%2fetc/public")[0] == 404
    gid, adm, _ = drawn_group()
    assert call("POST", f"/groups/{gid}/admin/remove/xyz", t=adm)[0] == 404


# ---- Data integrity ----

def test_D1_rules_locked_after_draw():
    gid, adm, toks = drawn_group()
    ids = [m["id"] for m in call("GET", f"/groups/{gid}/admin", t=adm)[1]["members"]]
    assert call("POST", f"/groups/{gid}/admin/exclusions", {"a": ids[0], "b": ids[1]}, t=adm)[0] == 409
    assert call("POST", f"/groups/{gid}/admin/unexclude", {"a": ids[0], "b": ids[1]}, t=adm)[0] == 409


def test_D2_log_is_capped():
    g = group()
    gid, adm = g["groupId"], g["adminToken"]
    for n in "AB":
        call("POST", f"/groups/{gid}/join", {"name": n})
    ids = {m["name"]: m["id"] for m in call("GET", f"/groups/{gid}/admin", t=adm)[1]["members"]}
    for _ in range(150):
        call("POST", f"/groups/{gid}/admin/exclusions", {"a": ids["A"], "b": ids["B"]}, t=adm)
        call("POST", f"/groups/{gid}/admin/unexclude", {"a": ids["A"], "b": ids["B"]}, t=adm)
    assert len(app.load(gid)["log"]) <= app.MAX_LOG


def test_D3_item_size_guard(monkeypatch):
    monkeypatch.setattr(app, "MAX_ITEM_BYTES", 3000)
    g = group()
    gid = g["groupId"]
    statuses = [call("POST", f"/groups/{gid}/join", {"name": f"Person {i}", "wishlist": ["x" * 100] * 10})[0] for i in range(10)]
    assert 413 in statuses and all(s in (201, 413) for s in statuses)


def test_D4_strongly_consistent_reads(monkeypatch):
    seen = {}

    class FakeTable:
        def get_item(self, **kw):
            seen.update(kw)
            return {"Item": {"pk": kw["Key"]["pk"], "v": 1, "data": json.dumps({"id": kw["Key"]["pk"]})}}

    monkeypatch.setattr(app, "TABLE", "t")
    monkeypatch.setattr(app, "_table", FakeTable(), raising=False)
    app.load("0123456789abcdef")
    assert seen.get("ConsistentRead") is True


# ---- Security ----

def test_S1_token_accepted_in_header():
    gid, adm, toks = drawn_group()
    assert call("GET", f"/groups/{gid}/me", headers={"X-SS-Token": toks["P0"]})[0] == 200
    assert call("GET", f"/groups/{gid}/admin", headers={"X-SS-Token": adm})[0] == 200


def test_S2_private_responses_not_cacheable():
    gid, adm, toks = drawn_group()
    h = call("GET", f"/groups/{gid}/me", m=toks["P0"])[2]
    assert h["cache-control"] == "no-store" and h["x-content-type-options"] == "nosniff"


def test_S3_group_ids_are_64_bit():
    assert len(group()["groupId"]) == 16


def test_S4_removed_member_gets_clear_410():
    gid, adm, toks = drawn_group()
    mid = [m for m in call("GET", f"/groups/{gid}/admin", t=adm)[1]["members"] if m["name"] == "P3"][0]["id"]
    call("POST", f"/groups/{gid}/admin/remove/{mid}", t=adm)
    s, r, _ = call("GET", f"/groups/{gid}/me", m=toks["P3"])
    assert s == 410 and "removed" in r["error"]


def test_S5_tokens_not_stored_in_plain_text():
    g = group(key="plain-check-0001")
    raw = json.dumps(app.load(g["groupId"]))
    assert g["adminToken"] not in raw and g["memberToken"] not in raw


def test_S6_unexpected_errors_return_json_500(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("db exploded")

    monkeypatch.setattr(app, "route", boom)
    s, r, h = call("GET", "/groups/0123456789abcdef/public")
    assert s == 500 and "db exploded" not in r["error"] and h["content-type"].startswith("application/json")


def test_S7_wrong_method_is_405():
    assert call("GET", "/groups")[0] == 405
