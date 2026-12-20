"""Secret Santa, Sorted: one Lambda behind a Function URL.

Each group is one DynamoDB item, written with an optimistic version check so two
people joining at the same moment can't overwrite each other.
"""
import datetime as dt
import hashlib
import json
import os
import re
import random
import secrets
import time

import draw as drawlib

TABLE = os.environ.get("TABLE_NAME")
_mem = {}  # local development store when TABLE_NAME is not set
import threading
_mem_lock = threading.Lock()

if TABLE:
    import boto3

    _table = boto3.resource("dynamodb").Table(TABLE)


class ApiError(Exception):
    def __init__(self, status, msg):
        super().__init__(msg)
        self.status, self.msg = status, msg


class Conflict(ApiError):
    """Someone else saved the group between our read and our write."""

    def __init__(self):
        super().__init__(409, "Lots of people are using this group right now. Please try again in a moment.")


CONFLICT_RETRIES = 8


# ---------- storage ----------

def load(gid):
    if TABLE:
        item = _table.get_item(Key={"pk": gid}).get("Item")
        if not item:
            raise ApiError(404, "Group not found")
        g = json.loads(item["data"])
        g["_v"] = int(item["v"])
        return g
    if gid not in _mem:
        raise ApiError(404, "Group not found")
    g = json.loads(_mem[gid][1])
    g["_v"] = _mem[gid][0]
    return g


def save(g, new=False):
    v = g.pop("_v", 0)
    data = json.dumps(g)
    if TABLE:
        from botocore.exceptions import ClientError

        try:
            if new:
                _table.put_item(
                    Item={"pk": g["id"], "v": 1, "data": data},
                    ConditionExpression="attribute_not_exists(pk)",
                )
            else:
                _table.put_item(
                    Item={"pk": g["id"], "v": v + 1, "data": data},
                    ConditionExpression="v = :v",
                    ExpressionAttributeValues={":v": v},
                )
        except ClientError as e:
            if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
                if new:
                    raise ApiError(409, "Please try again.")
                raise Conflict()
            raise
    else:
        with _mem_lock:  # atomic check-and-set, like DynamoDB's conditional put
            cur = _mem.get(g["id"])
            if new and cur:
                raise ApiError(409, "Exists")
            if not new and cur and cur[0] != v:
                raise Conflict()
            _mem[g["id"]] = ((v + 1) if not new else 1, data)


# ---------- helpers ----------

def h(token):
    return hashlib.sha256(token.encode()).hexdigest()


def clean(s, n=80):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s[:n]


def need_admin(g, token):
    if not token or h(token) != g["admin_hash"]:
        raise ApiError(403, "This organiser link is not valid.")


def find_member(g, token):
    if token:
        th = h(token)
        for m in g["members"]:
            if m["token_hash"] == th:
                return m
    raise ApiError(403, "This personal link is not valid.")


def by_id(g):
    return {m["id"]: m for m in g["members"]}


def name_of(g, mid):
    m = by_id(g).get(mid)
    return m["name"] if m else "?"


def log(g, text):
    g.setdefault("log", []).append({"t": int(time.time()), "text": text})


IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
POST_DAYS = 5  # typical inter-city courier time in India, with a buffer


def today_ist():
    return dt.datetime.now(IST).date()


def ship_by(g, santa, giftee, today=None):
    """Delivery advice for a Santa. `delivery` is one of:
    same_city    - hand it over on the day
    unknown_city - one of the two cities is missing, so a post-by date would be a guess
    post_by      - post by `shipBy` (today or later)
    late         - the normal post-by date has passed but the exchange hasn't: send express today
    over         - the exchange date has passed
    """
    today = today or today_ist()
    a, b = santa["city"].strip().lower(), giftee["city"].strip().lower()
    try:
        exchange = dt.date.fromisoformat(g["date"])
    except ValueError:
        exchange = None
    out = {"sameCity": False, "shipBy": None, "delivery": "unknown_city", "daysLeft": None}
    if exchange:
        out["daysLeft"] = (exchange - today).days
    if exchange and exchange < today:
        return {**out, "delivery": "over"}
    if a and b and a == b:
        return {**out, "sameCity": True, "delivery": "same_city"}
    if not a or not b or not exchange:
        return out
    post = exchange - dt.timedelta(days=POST_DAYS)
    if post >= today:
        return {**out, "shipBy": post.isoformat(), "delivery": "post_by"}
    return {**out, "delivery": "late"}


def new_member(name, city, wishlist):
    token = secrets.token_urlsafe(18)
    return token, {
        "id": secrets.token_hex(4),
        "name": clean(name, 40),
        "city": clean(city, 40),
        "wishlist": [clean(w, 120) for w in (wishlist or []) if clean(w)][:10],
        "token_hash": h(token),
        "joined": int(time.time()),
        "notice": None,
    }


def public_view(g):
    return {
        "id": g["id"],
        "name": g["name"],
        "budget": g["budget"],
        "date": g["date"],
        "drawn": g["assignment"] is not None,
        "members": [m["name"] for m in g["members"]],
    }


# ---------- routes ----------

def create_group(body):
    name = clean(body.get("name"), 60)
    org = clean(body.get("organizerName"), 40)
    if not name or not org:
        raise ApiError(400, "Group name and your name are required.")
    try:
        budget = max(0, min(100000, int(body.get("budget") or 0)))
    except (TypeError, ValueError):
        raise ApiError(400, "Budget must be a number.")
    date = clean(body.get("date"), 10)
    try:
        when = dt.date.fromisoformat(date)
    except ValueError:
        raise ApiError(400, "Pick the exchange date.")
    if when < today_ist():
        raise ApiError(400, "The exchange date has already passed. Pick today or a later date.")
    admin = secrets.token_urlsafe(18)
    mtoken, me = new_member(org, body.get("organizerCity"), body.get("wishlist"))
    g = {
        "id": secrets.token_hex(5),
        "name": name,
        "budget": budget,
        "date": date,
        "admin_hash": h(admin),
        "members": [me],
        "exclusions": [],
        "assignment": None,
        "questions": [],
        "created": int(time.time()),
    }
    log(g, f"{me['name']} created the group.")
    save(g, new=True)
    return 201, {"groupId": g["id"], "adminToken": admin, "memberToken": mtoken}


def join(g, body):
    if g["assignment"] is not None:
        raise ApiError(409, "The names have already been drawn. Ask the organiser to add you before the draw next time.")
    name = clean(body.get("name"), 40)
    if not name:
        raise ApiError(400, "Your name is required.")
    if any(m["name"].lower() == name.lower() for m in g["members"]):
        raise ApiError(409, "Someone with that name has already joined. Add your surname or initial.")
    if len(g["members"]) >= 60:
        raise ApiError(409, "This group is full.")
    token, m = new_member(name, body.get("city"), body.get("wishlist"))
    g["members"].append(m)
    log(g, f"{m['name']} joined.")
    save(g)
    return 201, {"memberToken": token, "memberId": m["id"]}


def admin_view(g):
    names = by_id(g)
    return 200, {
        **public_view(g),
        "members": [
            {"id": m["id"], "name": m["name"], "city": m["city"], "hasWishlist": bool(m["wishlist"])}
            for m in g["members"]
        ],
        "exclusions": [[a, b, names[a]["name"], names[b]["name"]] for a, b in g["exclusions"] if a in names and b in names],
        "log": g.get("log", [])[-20:],
    }


def add_exclusion(g, body):
    a, b = body.get("a"), body.get("b")
    ids = by_id(g)
    if a not in ids or b not in ids or a == b:
        raise ApiError(400, "Pick two different people.")
    pair = sorted([a, b])
    if pair not in [sorted(p) for p in g["exclusions"]]:
        g["exclusions"].append(pair)
        log(g, f"{ids[a]['name']} and {ids[b]['name']} won't draw each other.")
    save(g)
    return admin_view(g)


def remove_exclusion(g, body):
    pair = sorted([body.get("a"), body.get("b")])
    g["exclusions"] = [p for p in g["exclusions"] if sorted(p) != pair]
    save(g)
    return admin_view(g)


def do_draw(g):
    if g["assignment"] is not None:
        raise ApiError(409, "Names have already been drawn.")
    ids = [m["id"] for m in g["members"]]
    result, problems = drawlib.draw(ids, g["exclusions"])
    if result is None:
        names = by_id(g)
        msg = " ".join(problems)
        for mid, m in names.items():
            msg = msg.replace(mid, m["name"])
        raise ApiError(422, msg)
    g["assignment"] = result
    g["drawn_at"] = int(time.time())
    log(g, f"Names drawn for {len(ids)} people. Nobody, not even the organiser, can see the pairs.")
    save(g)
    return admin_view(g)


def remove_member(g, mid):
    ids = by_id(g)
    if mid not in ids:
        raise ApiError(404, "No such member.")
    leaver = ids[mid]
    if g["assignment"] is None:
        g["members"] = [m for m in g["members"] if m["id"] != mid]
        g["exclusions"] = [p for p in g["exclusions"] if mid not in p]
        log(g, f"{leaver['name']} left before the draw.")
        save(g)
        return admin_view(g)

    member_ids = [m["id"] for m in g["members"]]
    if len(member_ids) - 1 < 3:
        raise ApiError(409, "Removing them would leave fewer than 3 people.")
    new, changed, method = drawlib.repair_after_dropout(g["assignment"], mid, member_ids, g["exclusions"])
    if new is None:
        raise ApiError(422, "Can't fix the draw without breaking an exclusion. Remove an exclusion first.")
    g["assignment"] = new
    g["members"] = [m for m in g["members"] if m["id"] != mid]
    g["exclusions"] = [p for p in g["exclusions"] if mid not in p]
    g["questions"] = [q for q in g["questions"] if mid not in (q["from"], q["to"])]
    for m in g["members"]:
        if m["id"] in changed:
            m["notice"] = "Your match has changed because someone left the group. Your new person is below."
    word = {"handover": "1 person's match changed", "swap": "2 people's matches changed", "redraw": f"names redrawn ({len(changed)} changed)"}[method]
    log(g, f"{leaver['name']} dropped out; {word}. Everyone else keeps their match, and the pairs stay secret.")
    save(g)
    return admin_view(g)


def me_view(g, me):
    out = {
        "group": public_view(g),
        "me": {"id": me["id"], "name": me["name"], "city": me["city"], "wishlist": me["wishlist"]},
        "notice": me.get("notice"),
        "giftee": None,
        "askedByMe": [],
        "askedOfMe": [],
    }
    a = g["assignment"]
    if a is not None and me["id"] in a:
        giftee = by_id(g)[a[me["id"]]]
        out["giftee"] = {"name": giftee["name"], "city": giftee["city"], "wishlist": giftee["wishlist"], **ship_by(g, me, giftee)}
        out["askedByMe"] = [
            {"id": q["id"], "text": q["text"], "answer": q.get("answer")}
            for q in g["questions"] if q["from"] == me["id"] and q["to"] == giftee["id"]
        ]
    if a is not None:
        my_santa = next((s for s, r in a.items() if r == me["id"]), None)
        out["askedOfMe"] = [
            {"id": q["id"], "text": q["text"], "answer": q.get("answer")}
            for q in g["questions"] if q["to"] == me["id"] and q["from"] == my_santa
        ]
    return 200, out


def update_me(g, me, body):
    if "city" in body:
        me["city"] = clean(body["city"], 40)
    if "wishlist" in body:
        me["wishlist"] = [clean(w, 120) for w in body["wishlist"] if clean(w)][:10]
    if body.get("dismissNotice"):
        me["notice"] = None
    save(g)
    return me_view(g, me)


def ask(g, me, body):
    if g["assignment"] is None:
        raise ApiError(409, "Names haven't been drawn yet.")
    text = clean(body.get("text"), 200)
    if not text:
        raise ApiError(400, "Type a question.")
    mine = [q for q in g["questions"] if q["from"] == me["id"]]
    if len(mine) >= 10:
        raise ApiError(429, "That's enough questions for one exchange!")
    g["questions"].append({"id": secrets.token_hex(4), "from": me["id"], "to": g["assignment"][me["id"]], "text": text, "answer": None})
    save(g)
    return me_view(g, me)


def answer(g, me, body):
    qid = body.get("id")
    for q in g["questions"]:
        if q["id"] == qid and q["to"] == me["id"]:
            q["answer"] = clean(body.get("text"), 200)
            save(g)
            return me_view(g, me)
    raise ApiError(404, "Question not found.")


# ---------- router ----------

def route(method, path, query, body):
    parts = [p for p in path.split("/") if p]
    if parts[:1] != ["groups"]:
        raise ApiError(404, "Not found")
    if method == "POST" and len(parts) == 1:
        return create_group(body)
    if len(parts) < 3:
        raise ApiError(404, "Not found")
    g = load(parts[1])
    action = parts[2]
    t, m = query.get("t"), query.get("m")

    if action == "public" and method == "GET":
        return 200, public_view(g)
    if action == "join" and method == "POST":
        return join(g, body)
    if action == "admin":
        need_admin(g, t)
        sub = parts[3] if len(parts) > 3 else ""
        if method == "GET" and not sub:
            return admin_view(g)
        if method == "POST" and sub == "exclusions":
            return add_exclusion(g, body)
        if method == "POST" and sub == "unexclude":
            return remove_exclusion(g, body)
        if method == "POST" and sub == "draw":
            return do_draw(g)
        if method == "POST" and sub == "remove" and len(parts) > 4:
            return remove_member(g, parts[4])
    if action == "me":
        me = find_member(g, m)
        sub = parts[3] if len(parts) > 3 else ""
        if method == "GET" and not sub:
            return me_view(g, me)
        if method == "POST" and sub == "update":
            return update_me(g, me, body)
        if method == "POST" and sub == "ask":
            return ask(g, me, body)
        if method == "POST" and sub == "answer":
            return answer(g, me, body)
    raise ApiError(404, "Not found")


def handler(event, context=None):
    method = event.get("requestContext", {}).get("http", {}).get("method", "GET")
    if method == "OPTIONS":
        return {"statusCode": 204}
    path = event.get("rawPath", "/")
    query = event.get("queryStringParameters") or {}
    try:
        raw = event.get("body") or "{}"
        if event.get("isBase64Encoded"):
            import base64

            raw = base64.b64decode(raw).decode()
        body = json.loads(raw) if raw else {}
        # A version clash means another request saved first. Re-read the latest
        # group and apply this request again, instead of failing the user.
        for attempt in range(CONFLICT_RETRIES):
            try:
                status, data = route(method, path, query, body)
                break
            except Conflict:
                if attempt == CONFLICT_RETRIES - 1:
                    raise
                time.sleep(random.uniform(0.005, 0.03) * (attempt + 1))
    except ApiError as e:
        status, data = e.status, {"error": e.msg}
    except json.JSONDecodeError:
        status, data = 400, {"error": "Bad request"}
    return {"statusCode": status, "headers": {"content-type": "application/json"}, "body": json.dumps(data)}
