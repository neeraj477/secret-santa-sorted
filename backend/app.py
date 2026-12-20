"""Secret Santa, Sorted: one Lambda behind a Function URL.

Each group is one DynamoDB item, written with an optimistic version check so two
people joining at the same moment can't overwrite each other. Every write that a
client might retry (create, join, ask, draw, remove) is idempotent; see
"Engineering audit" in the README for the reasoning behind each safeguard.
"""
import datetime as dt
import hashlib
import hmac
import json
import logging
import os
import random
import re
import secrets
import threading
import time
import unicodedata

import draw as drawlib

log_ = logging.getLogger()
log_.setLevel(logging.INFO)

TABLE = os.environ.get("TABLE_NAME")
# Server secret used to derive tokens from idempotency keys (see derive()).
# deploy.sh generates it once and keeps it across redeploys.
SECRET = (os.environ.get("SS_SECRET") or secrets.token_hex(32)).encode()

_mem = {}  # local development store when TABLE_NAME is not set
_mem_lock = threading.Lock()

if TABLE:
    import boto3

    _table = boto3.resource("dynamodb").Table(TABLE)

MAX_MEMBERS = 60
MAX_WISHLIST = 10
MAX_QUESTIONS_PER_MEMBER = 10
MAX_LOG = 100
MAX_ITEM_BYTES = 350_000  # DynamoDB's hard item limit is 400 KB; keep headroom
MAX_DAYS_AHEAD = 400
CONFLICT_RETRIES = 8
GID_RE = re.compile(r"^[0-9a-f]{16}$")
MID_RE = re.compile(r"^[0-9a-f]{8}$")
KEY_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
ZERO_WIDTH = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u200e\u200f\u2060\ufeff\u00ad"), None)


class ApiError(Exception):
    def __init__(self, status, msg):
        super().__init__(msg)
        self.status, self.msg = status, msg


class Conflict(ApiError):
    """Someone else saved the group between our read and our write."""

    def __init__(self):
        super().__init__(409, "Lots of people are using this group right now. Please try again in a moment.")


# ---------- storage ----------

def load(gid):
    if not GID_RE.match(gid or ""):
        raise ApiError(404, "Group not found")
    if TABLE:
        # Strongly consistent: right after a write (e.g. the draw) the next read
        # must see it, or a person could be told "waiting for the draw" after it happened.
        item = _table.get_item(Key={"pk": gid}, ConsistentRead=True).get("Item")
        if not item:
            raise ApiError(404, "Group not found")
        g = json.loads(item["data"])
        g["_v"] = int(item["v"])
        return g
    with _mem_lock:
        if gid not in _mem:
            raise ApiError(404, "Group not found")
        v, data = _mem[gid]
    g = json.loads(data)
    g["_v"] = v
    return g


def save(g, new=False):
    v = g.pop("_v", 0)
    g["log"] = g.get("log", [])[-MAX_LOG:]
    data = json.dumps(g, separators=(",", ":"))
    if len(data.encode()) > MAX_ITEM_BYTES:
        g["_v"] = v
        raise ApiError(413, "This group has reached its size limit. Try shorter wishlists or fewer questions.")
    if TABLE:
        from botocore.exceptions import ClientError

        try:
            if new:
                _table.put_item(Item={"pk": g["id"], "v": 1, "data": data}, ConditionExpression="attribute_not_exists(pk)")
            else:
                _table.put_item(
                    Item={"pk": g["id"], "v": v + 1, "data": data},
                    ConditionExpression="v = :v",
                    ExpressionAttributeValues={":v": v},
                )
        except ClientError as e:
            if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise Exists() if new else Conflict()
            raise
    else:
        with _mem_lock:  # atomic check-and-set, like DynamoDB's conditional put
            cur = _mem.get(g["id"])
            if new and cur:
                raise Exists()
            if not new and (cur is None or cur[0] != v):
                raise Conflict()
            _mem[g["id"]] = (1 if new else v + 1, data)


class Exists(ApiError):
    def __init__(self):
        super().__init__(409, "Already exists.")


# ---------- helpers ----------

def h(token):
    return hashlib.sha256(token.encode()).hexdigest()


def same(a, b):
    """Constant-time comparison, so response timing can't leak how much of a token matched."""
    return hmac.compare_digest(str(a), str(b))


def derive(purpose, *parts):
    """A token or id derived from the request's idempotency key.

    Replaying the same request yields the same token, so a retried "create" or
    "join" returns the original result instead of creating a duplicate, and we
    never have to store a plain-text token to replay it.
    """
    msg = "|".join((purpose,) + parts).encode()
    return hmac.new(SECRET, msg, hashlib.sha256).hexdigest()


def token_from(raw_hex):
    return raw_hex[:32]


def clean(s, n=80):
    """Normalise user text: NFKC, strip invisible and control characters, collapse spaces."""
    if s is None:
        return ""
    if not isinstance(s, (str, int, float)) or isinstance(s, bool):
        raise ApiError(400, "Expected text.")
    s = unicodedata.normalize("NFKC", str(s)).translate(ZERO_WIDTH)
    s = "".join(ch for ch in s if unicodedata.category(ch)[0] != "C" or ch in " \t\n")
    return re.sub(r"\s+", " ", s).strip()[:n]


def name_key(s):
    return clean(s).casefold()


def wishlist_of(raw):
    """A list of up to 10 distinct ideas. Accepts a list, or newline-separated text."""
    if raw is None:
        return []
    if isinstance(raw, str):
        raw = raw.splitlines()
    if not isinstance(raw, list):
        raise ApiError(400, "Wishlist must be a list.")
    out, seen = [], set()
    for w in raw:
        item = clean(w, 120)
        if item and item.casefold() not in seen:
            seen.add(item.casefold())
            out.append(item)
    return out[:MAX_WISHLIST]


def budget_of(raw):
    if raw in (None, ""):
        return 0
    if isinstance(raw, bool):
        raise ApiError(400, "Budget must be a number.")
    try:
        val = float(str(raw).replace(",", "").replace("₹", "").strip())
    except ValueError:
        raise ApiError(400, "Budget must be a number.")
    if val != val or val < 0 or val > 100000:  # NaN, negative, absurd
        raise ApiError(400, "Budget must be between ₹0 and ₹1,00,000.")
    return int(round(val))


def need_admin(g, token):
    if not token or not same(h(token), g["admin_hash"]):
        raise ApiError(403, "This organiser link is not valid.")


def find_member(g, token):
    if token:
        th = h(token)
        for m in g["members"]:
            if same(m["token_hash"], th):
                return m
        for r in g.get("removed", []):
            if same(r.get("token_hash", ""), th):
                raise ApiError(410, "The organiser has removed you from this exchange.")
    raise ApiError(403, "This personal link is not valid.")


def by_id(g):
    return {m["id"]: m for m in g["members"]}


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
    a, b = name_key(santa["city"]), name_key(giftee["city"])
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


def new_member(key, gid, name, city, wishlist):
    token = token_from(derive("member", gid, key))
    return token, {
        "id": derive("member-id", gid, key)[:8],
        "name": clean(name, 40),
        "city": clean(city, 40),
        "wishlist": wishlist_of(wishlist),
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

def create_group(body, key):
    name = clean(body.get("name"), 60)
    org = clean(body.get("organizerName"), 40)
    if not name or not org:
        raise ApiError(400, "Group name and your name are required.")
    budget = budget_of(body.get("budget"))
    date = clean(body.get("date"), 10)
    try:
        when = dt.date.fromisoformat(date)
    except ValueError:
        raise ApiError(400, "Pick the exchange date.")
    today = today_ist()
    if when < today:
        raise ApiError(400, "The exchange date has already passed. Pick today or a later date.")
    if (when - today).days > MAX_DAYS_AHEAD:
        raise ApiError(400, "Pick an exchange date within the next year.")

    gid = derive("group", key)[:16]
    admin = token_from(derive("admin", gid, key))
    mtoken, me = new_member(key, gid, org, body.get("organizerCity"), body.get("wishlist"))
    g = {
        "id": gid,
        "name": name,
        "budget": budget,
        "date": date,
        "admin_hash": h(admin),
        "members": [me],
        "removed": [],
        "exclusions": [],
        "assignment": None,
        "questions": [],
        "created": int(time.time()),
    }
    log(g, f"{me['name']} created the group.")
    try:
        save(g, new=True)
    except Exists:
        # Same idempotency key seen before: the group is already there. Return it.
        existing = load(gid)
        if not same(existing["admin_hash"], h(admin)):
            raise ApiError(409, "Please try again.")
    return 201, {"groupId": gid, "adminToken": admin, "memberToken": mtoken}


def join(g, body, key):
    name = clean(body.get("name"), 40)
    token, m = new_member(key, g["id"], name, body.get("city"), body.get("wishlist"))
    # Idempotent replay: this exact join already happened (e.g. the response was lost).
    if any(x["id"] == m["id"] and same(x["token_hash"], m["token_hash"]) for x in g["members"]):
        return 201, {"memberToken": token, "memberId": m["id"]}
    if g["assignment"] is not None:
        raise ApiError(409, "The names have already been drawn. Ask the organiser to add you before the draw next time.")
    if not name:
        raise ApiError(400, "Your name is required.")
    if any(name_key(x["name"]) == name_key(name) for x in g["members"]):
        raise ApiError(409, "Someone with that name has already joined. Add your surname or initial.")
    if len(g["members"]) >= MAX_MEMBERS:
        raise ApiError(409, "This group is full.")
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


def rules_locked(g):
    if g["assignment"] is not None:
        raise ApiError(409, "Names have already been drawn, so the rules are locked.")


def add_exclusion(g, body):
    rules_locked(g)
    a, b = body.get("a"), body.get("b")
    ids = by_id(g)
    if a not in ids or b not in ids or a == b:
        raise ApiError(400, "Pick two different people.")
    pair = sorted([a, b])
    if pair not in [sorted(p) for p in g["exclusions"]]:  # idempotent: adding twice is a no-op
        g["exclusions"].append(pair)
        log(g, f"{ids[a]['name']} and {ids[b]['name']} won't draw each other.")
        save(g)
    return admin_view(g)


def remove_exclusion(g, body):
    rules_locked(g)
    pair = sorted([str(body.get("a")), str(body.get("b"))])
    kept = [p for p in g["exclusions"] if sorted(p) != pair]
    if len(kept) != len(g["exclusions"]):  # idempotent: removing a missing rule is a no-op
        g["exclusions"] = kept
        save(g)
    return admin_view(g)


def do_draw(g):
    if g["assignment"] is not None:
        return admin_view(g)  # idempotent: a retried draw returns the existing result, never redraws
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
    if not MID_RE.match(mid or ""):
        raise ApiError(404, "No such member.")
    ids = by_id(g)
    if mid not in ids:
        if any(r["id"] == mid for r in g.get("removed", [])):
            return admin_view(g)  # idempotent: already removed
        raise ApiError(404, "No such member.")
    leaver = ids[mid]
    tomb = {"id": mid, "name": leaver["name"], "token_hash": leaver["token_hash"], "t": int(time.time())}
    if g["assignment"] is None:
        g["members"] = [m for m in g["members"] if m["id"] != mid]
        g["exclusions"] = [p for p in g["exclusions"] if mid not in p]
        g.setdefault("removed", []).append(tomb)
        log(g, f"{leaver['name']} left before the draw.")
        save(g)
        return admin_view(g)

    member_ids = [m["id"] for m in g["members"]]
    if len(member_ids) - 1 < 3:
        raise ApiError(409, "Removing them would leave fewer than 3 people.")
    new, changed, method = drawlib.repair_after_dropout(g["assignment"], mid, member_ids, g["exclusions"])
    if new is None:
        raise ApiError(422, "Can't fix the draw without breaking an exclusion.")
    g["assignment"] = new
    g["members"] = [m for m in g["members"] if m["id"] != mid]
    g["exclusions"] = [p for p in g["exclusions"] if mid not in p]
    g["questions"] = [q for q in g["questions"] if mid not in (q["from"], q["to"])]
    g.setdefault("removed", []).append(tomb)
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
    changed = False
    if "city" in body:
        city = clean(body["city"], 40)
        changed |= city != me["city"]
        me["city"] = city
    if "wishlist" in body:
        wl = wishlist_of(body["wishlist"])
        changed |= wl != me["wishlist"]
        me["wishlist"] = wl
    if body.get("dismissNotice") and me.get("notice"):
        me["notice"] = None
        changed = True
    if changed:  # no-op updates don't write (and don't bump the version)
        save(g)
    return me_view(g, me)


def ask(g, me, body, key):
    if g["assignment"] is None:
        raise ApiError(409, "Names haven't been drawn yet.")
    qid = derive("question", g["id"], me["id"], key)[:8]
    if any(q["id"] == qid for q in g["questions"]):
        return me_view(g, me)  # idempotent replay
    text = clean(body.get("text"), 200)
    if not text:
        raise ApiError(400, "Type a question.")
    mine = [q for q in g["questions"] if q["from"] == me["id"]]
    if len(mine) >= MAX_QUESTIONS_PER_MEMBER:
        raise ApiError(429, "That's enough questions for one exchange!")
    g["questions"].append({"id": qid, "from": me["id"], "to": g["assignment"][me["id"]], "text": text, "answer": None})
    save(g)
    return me_view(g, me)


def answer(g, me, body):
    qid = body.get("id")
    text = clean(body.get("text"), 200)
    if not text:
        raise ApiError(400, "Type an answer.")
    for q in g["questions"]:
        if q["id"] == qid and q["to"] == me["id"]:
            if q.get("answer") != text:  # idempotent
                q["answer"] = text
                save(g)
            return me_view(g, me)
    raise ApiError(404, "Question not found.")


# ---------- router ----------

def route(method, path, query, headers, body):
    parts = [p for p in path.split("/") if p]
    key = headers.get("idempotency-key") or ""
    if key and not KEY_RE.match(key):
        raise ApiError(400, "Bad idempotency key.")
    key = key or secrets.token_hex(16)  # no key: behave like a fresh request

    if parts[:1] != ["groups"]:
        raise ApiError(404, "Not found")
    if len(parts) == 1:
        if method != "POST":
            raise ApiError(405, "Method not allowed")
        return create_group(body, key)
    if len(parts) < 3:
        raise ApiError(404, "Not found")
    g = load(parts[1])
    action = parts[2]
    # Tokens travel in a header, so they don't end up in access logs or browser history.
    # The query string is still accepted for old links.
    tok = headers.get("x-ss-token") or query.get("t") or query.get("m")

    if action == "public" and method == "GET":
        return 200, public_view(g)
    if action == "join" and method == "POST":
        return join(g, body, key)
    if action == "admin":
        need_admin(g, tok)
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
        me = find_member(g, tok)
        sub = parts[3] if len(parts) > 3 else ""
        if method == "GET" and not sub:
            return me_view(g, me)
        if method == "POST" and sub == "update":
            return update_me(g, me, body)
        if method == "POST" and sub == "ask":
            return ask(g, me, body, key)
        if method == "POST" and sub == "answer":
            return answer(g, me, body)
    raise ApiError(404, "Not found")


RESPONSE_HEADERS = {
    "content-type": "application/json; charset=utf-8",
    # Pages contain private data (who you're buying for); never cache them.
    "cache-control": "no-store",
    "x-content-type-options": "nosniff",
}


def handler(event, context=None):
    method = event.get("requestContext", {}).get("http", {}).get("method", "GET")
    if method == "OPTIONS":
        return {"statusCode": 204, "headers": {"cache-control": "no-store"}}
    path = event.get("rawPath", "/")
    query = event.get("queryStringParameters") or {}
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    try:
        raw = event.get("body") or "{}"
        if event.get("isBase64Encoded"):
            import base64

            raw = base64.b64decode(raw).decode()
        body = json.loads(raw) if raw else {}
        if not isinstance(body, dict):
            raise ApiError(400, "Bad request")
        # A version clash means another request saved first. Re-read the latest
        # group and apply this request again, instead of failing the user.
        for attempt in range(CONFLICT_RETRIES):
            try:
                status, data = route(method, path, query, headers, body)
                break
            except Conflict:
                if attempt == CONFLICT_RETRIES - 1:
                    raise
                time.sleep(random.uniform(0.005, 0.03) * (attempt + 1))
    except ApiError as e:
        status, data = e.status, {"error": e.msg}
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
        status, data = 400, {"error": "Bad request"}
    except Exception:  # never leak a stack trace or return a bare 502
        log_.exception("unhandled error on %s %s", method, path)
        status, data = 500, {"error": "Something went wrong on our side. Please try again."}
    return {"statusCode": status, "headers": RESPONSE_HEADERS, "body": json.dumps(data)}
