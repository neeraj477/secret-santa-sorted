# 🎁 Secret Santa, Sorted

**Winter Hacks 2026 · Team Kaleshi_Coderz (Neeraj Mahajan, Simran Kumari)**

**AWS:** built for AWS Lambda (Python 3.12) + Amazon DynamoDB + AWS Amplify (`template.yaml` / `deploy.sh`). The demo runs locally with the AWS SAM CLI and the AWS Lambda Runtime Interface Emulator (see [Run it](#run-it)).  
**Demo video:** https://youtu.be/VkE9xuhnvT0

A Secret Santa for friends who live in different cities. Set a budget, share one link, mark who shouldn't draw whom, and draw. Everyone sees only their own person, not even the organiser can see the pairs. If someone drops out after the draw, the app re-routes their gift and changes as few matches as possible, so nobody else's surprise is spoiled.

---

## The problem

A Secret Santa run over WhatsApp tends to go wrong in the same three ways:

1. **The draw.** Someone writes names on chits, or uses a random picker, and then a couple draws each other, or you get the same person as last year. Redraw, repeat.
2. **The organiser knows everything.** Whoever runs the draw sees all the pairs, so it isn't secret for them.
3. **Someone drops out.** Two days before the exchange one person can't make it. Now their Santa has nobody to buy for, and the person they were buying for gets nothing. Fixing it usually means telling people who has whom, or redrawing everything.

And when friends are spread across cities after college, a gift that has to be posted needs to leave days earlier than one handed over in person, which nobody thinks about until it's too late.

## Who it's for

The person who organises the gift exchange for a friend group, a hostel floor or an office team, especially one spread across cities. Everyone else just taps a link.

## What it does

- **One join link.** The organiser creates a group (name, budget in ₹, exchange date) and shares the link. Friends join with their name, city and a wishlist. No sign-up, no app install.
- **Rules for the draw.** Mark couples, siblings or last year's pairs so they can't draw each other.
- **A draw that always works, or tells you why it can't.** See "The hard part" below.
- **Truly secret.** The organiser's view never contains the pairs. Each person has a private link that shows only who *they* are buying for.
- **Ship-by date.** If your person lives in a different city, you're told to post the gift 5 days before the exchange. Same city means hand it over on the day.
- **Anonymous questions.** Ask your person "tea or coffee?" or "what's your size?". They see the question and can answer, but never see who asked.
- **Late dropouts handled quietly.** The organiser marks someone as dropped out. Usually exactly one other person's match changes (sometimes two), that person sees a notice on their page, and everyone else's match stays the same.

## The hard part

### A valid draw, with rules

A Secret Santa draw is a **perfect matching** in a bipartite graph: givers on one side, receivers on the other, with an edge giver → receiver only when that pairing is allowed (not yourself, not an excluded pair). We use that in two steps:

1. **Is a draw possible at all?** Kuhn's augmenting-path algorithm finds a perfect matching if one exists. If none exists (say three people are all excluded from each other), the organiser is told *which people* are blocking it, so they know which rule to remove. It never loops forever on impossible rules.
2. **Pick one fairly.** The matching search alone favours some draws: in our tests, with 4 people some draws came up 1.4× as often as others, and 1.9× with two couples excluded. So the actual draw is sampled **uniformly**: shuffle the receivers and keep the first shuffle that breaks no rule. Every valid draw is exactly equally likely. For extremely constrained groups it falls back to randomising the known-valid matching with rule-preserving swaps.

It's fast: under 1 ms per draw for 60 people with 15 couples. Fairness is covered by tests that compare the observed spread against all valid draws.

### A dropout, without spoiling the secret

When person X drops out, X's Santa (S) has lost their giftee and X's giftee (G) has lost their Santa. The repair tries, in order:

1. **Handover:** S now buys for G. *One* match changes. Works unless S and G are excluded from each other, or are the same person.
2. **Swap:** find one other giver A where S → (A's giftee) and A → G are both allowed. *Two* matches change.
3. **Redraw:** only if nothing smaller works.

Only the people whose match changed see a notice. Everyone else keeps their match, and nobody, the organiser included, learns who had whom. This logic is tested over hundreds of random groups (`backend/test_app.py`).

## Engineering audit: bugs found and fixed

After the first working version we audited the whole stack (API, data model, frontend, deploy script) for idempotency, concurrency, consistency, validation, security and reliability problems. Every item below was **reproduced first** (by a test or a probe script against the old code) and then fixed. `backend/test_audit.py` holds one regression test per backend item: the old backend fails 32 of its 38 tests, and the new one passes all of them.

### Headline bugs

| ID | Bug | Fix | Test |
|---|---|---|---|
| B1 | **Wrong delivery advice.** "Post by" was always exchange − 5 days, even if that date had passed or a city was missing; exchange dates in the past were accepted. | Advice is one of `same_city`, `post_by`, `late` (send express), `unknown_city`, `over`. Past dates are rejected by the API and greyed out in the date picker. | `test_ship_by_advice`, `test_past_exchange_date_rejected` |
| B2 | **Simultaneous joins failed.** The optimistic version check caught the clash but returned *"Someone else just changed this group"* to the user, who wasn't added (1 in 20 under load). | On a version conflict, re-read and re-apply the request (up to 8 tries with jittered backoff). 200 of 200 simultaneous joins succeed. | `test_concurrent_join_is_retried_not_failed`, `test_many_simultaneous_joins` |
| B3 | **Biased draw.** The matching search favoured some pairings: 1.4× with 4 people, 1.9× with two couples. | Matching only checks feasibility; the draw itself is uniform rejection sampling, with a rule-preserving swap walk as fallback. | `test_draw_is_fair_*` |

### Idempotency

Every write a client might retry (double-click, flaky mobile network, a timeout after the server already saved) now gives the same result whether it runs once or many times. The client sends an `Idempotency-Key` header, one UUID per user action, reused on retries. Instead of storing a "key → response" table, the server **derives** the new group id, member id, question id and tokens from the key with `HMAC(server secret, key)`. A replay therefore recomputes exactly the same ids and tokens and finds the record already there, and tokens are never stored in plain text (only SHA-256 hashes are).

| ID | Bug | Fix |
|---|---|---|
| I1 | Retrying **create group** made a duplicate group. | Group id and tokens derived from the key; a conditional put that finds the group already there returns it. |
| I2 | Retrying **join** after a lost response failed with *"name already taken"*, leaving the person with no private link. | Member id and token derived from the key; a replay returns the same link. |
| I3 | Retrying a join that had succeeded, after the organiser drew names, failed with *"already drawn"*. | The replay check runs before the "already drawn" check. |
| I4 | Retrying **draw** returned 409 even though the draw had succeeded. | Draw is idempotent: if names are drawn, return the current state; never redraw. |
| I5 | Retrying **remove member** returned 404. | Removed members are remembered; removing again returns 200. |
| I6 | Retrying **ask** stored duplicate questions. | Question id derived from the key. |
| I7 | No-op updates (same city and wishlist) still wrote and bumped the version, causing needless conflicts for others. | Write only when something changed. The same applies to rule add/remove and answers (I8). |
| I8 | Adding an existing rule or removing a missing one still wrote. | Both are no-ops without a write. |
| I9 | Malformed idempotency keys were accepted. | Validated: `[A-Za-z0-9_-]{8,64}`. |

### Concurrency and consistency

| ID | Bug | Fix |
|---|---|---|
| C1 | DynamoDB reads were **eventually consistent**: right after the draw, a member's page could still say "waiting for the draw". | `ConsistentRead=True` on every load. |
| C2 | The local store's check-then-write wasn't atomic across threads, so two writers could both pass the version check. | Guarded by a lock, matching DynamoDB's conditional put. |
| C3 | Dev server's listen backlog was 5, so bursts of joins got connection resets. | Backlog 256. |

### Input validation

| ID | Bug | Fix |
|---|---|---|
| V1 | A wishlist sent as text was split into **single letters** (`"socks"` → `s, o, c, k, s`). | Text is split by lines; anything else that isn't a list is rejected. |
| V2 | Duplicate wishlist items were kept, which also caused duplicate React keys and rendering glitches. | Deduplicated case-insensitively; capped at 10. |
| V3 | A decimal budget (`499.99`) was rejected with a confusing "must be a number". | Decimals accepted and rounded. |
| V4 | A negative budget was silently set to 0, and `true` was accepted as ₹1. | Must be a number from 0 to 1,00,000; booleans, NaN and ∞ rejected. |
| V5 | Exchange dates years ahead (year 9999) were accepted. | Must be within the next year. |
| V6 | A JSON body that wasn't an object (`[1,2]`, `null`, `42`) **crashed** the Lambda, returning a bare 502. | Rejected with 400. |
| V7 | Non-text fields (objects, numbers) were stored as Python reprs like `"{'x': 1}"`. | Rejected with 400. |
| V8 | **Look-alike names** with zero-width characters or full-width letters (`Sim​ran`, `ＳＩＭＲＡＮ`) got past the duplicate-name check. | NFKC normalisation, invisible characters stripped, case-folded comparison. |
| V9 | Control and bidi-override characters (e.g. U+202E, which reverses text) could be stored to spoof names. | All Unicode control and format characters stripped. |
| V10 | An empty answer was accepted and then displayed as "waiting for an answer". | Rejected. |
| V11 | Malformed group and member ids went straight to the database. | Validated by pattern before any lookup. |

### Data integrity and limits

| ID | Bug | Fix |
|---|---|---|
| D1 | Draw rules could still be changed **after the draw** through the API, so the live draw could break a rule. | Rules are locked once names are drawn (409). |
| D2 | The activity log grew forever. | Capped at the latest 100 entries. |
| D3 | A busy group could exceed DynamoDB's 400 KB item limit, making every later write fail with a 500. | Size checked before writing; over 350 KB returns a clear 413. |

### Security and privacy

| ID | Bug | Fix |
|---|---|---|
| S1 | Private tokens travelled in the **query string**, so they ended up in access logs and browser history. | Sent in an `x-ss-token` header (query string still accepted for old links). Page links keep tokens in the `#fragment`, which browsers never send to servers. |
| S2 | Private responses (who you're buying for) had no cache headers, so they could be cached by browsers or proxies. | `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, and `fetch(..., {cache: "no-store"})`. |
| S3 | Group ids were 40 bits, short enough to scan for groups (each group's public page lists members' names). | 64-bit ids. |
| S4 | Token checks used `==`, a comparison whose timing can leak how much of a token matched. | `hmac.compare_digest`. |
| S5 | Unhandled errors returned a bare 502 with no JSON (and no CORS), so the UI couldn't show a message. | Catch-all returns JSON 500 without internals; details go to CloudWatch. |
| S6 | API CORS allowed **any origin**. | After deploy, restricted to the app's Amplify domain (plus localhost). |
| S7 | Wrong HTTP method returned 404. | 405. |
| S8 | A removed member's link said "not valid", with no explanation. | 410 *"The organiser has removed you from this exchange."* |
| S9 | No referrer policy. | `<meta name="referrer" content="no-referrer">`. |

### Frontend reliability

| ID | Bug | Fix |
|---|---|---|
| F1 | No request timeout: on a bad network, a button could spin forever. | 15 s timeout with `AbortController`. |
| F2 | No retry on transient failures (network blip, 5xx, 429). | Up to 2 retries with exponential backoff and jitter. Safe because every write is idempotent (I1–I8). Verified in a browser by dropping the first response: the retry reused the key and got the original group back. |
| F3 | Raw browser errors like *"Failed to fetch"* were shown to users. | Plain-language messages for timeouts and network failures. |
| F4 | The organiser's page didn't update as friends joined from their phones. | Polls every 15 s until the draw, and refreshes when the tab regains focus. |
| F5 | A member's page stayed on "waiting for the draw" until reloaded, and new answers didn't appear. | Polls every 20 s while waiting, and refreshes on focus. |
| F6 | The rule picker let you choose the same person on both sides, which the API then rejected. | Picking someone on one side clears them from the other. |
| F7 | Dark-mode users saw a white flash on every load. | Theme applied before the first render. |
| F8 | The browser tab title never changed. | Per-page titles. |
| F9 | Lists used names as React keys, so duplicates collided. | Index keys. |

### Deploy script (`deploy.sh`)

| ID | Bug | Fix |
|---|---|---|
| P1 | Re-running after a half-finished deploy failed on "permission statement already exists". | Permission steps are idempotent. |
| P2 | Redeploys updated the code but never the configuration (environment variables, timeout). | `update-function-configuration` on every deploy. |
| P3 | No persistent secret for token derivation. | Generated once with `openssl rand`, then kept across redeploys so existing links keep working. |
| P4 | The zip uploaded to Amplify included stale bundles from older builds. | Only files referenced by `index.html` are uploaded. |
| P5 | If Amplify hadn't finished after 2 minutes, the script stayed silent. | Prints a warning. |
| P6 | The local dev server dropped request headers, so it behaved differently from Lambda (the header token was never seen). | Headers forwarded. |

**Total: 53 issues found and fixed** (3 headline + 50 from the audit). We didn't pad the list. Smaller polish items, such as copy changes and the top-bar title truncation, aren't counted.

## Where AWS fits

```
 Browser ──► AWS Amplify Hosting (React + Cloudscape single-page app)
    │
    └──► AWS Lambda (Python 3.12) via a Lambda Function URL
              │
              └──► Amazon DynamoDB (one item per group, on-demand)
```

| Service | What it does here |
|---|---|
| **AWS Amplify Hosting** | Serves the frontend (`frontend/`) over HTTPS with a shareable URL. |
| **Cloudscape Design System** (AWS open source) | The whole UI is built with Cloudscape, the design system behind the AWS Management Console, so it feels familiar, works in light and dark mode, and is accessible out of the box. |
| **AWS Lambda + Function URL** | The whole API (`backend/app.py`): create/join groups, rules, the draw, dropout repair, private pages, anonymous questions. One function and no servers to manage. |
| **Amazon DynamoDB** | Stores each group as one item. Writes use a version number with a conditional put, so two friends joining at the same moment can't overwrite each other. |
| **AWS IAM** | The Lambda role can only `GetItem`/`PutItem` on its own table. |
| **AWS CloudShell** | Where we deploy from (`deploy.sh`), so no local AWS setup is needed. |

Everything runs on the AWS Free Tier. Tokens in links are random, and only their SHA-256 hashes are stored.

## Run it

**Locally, with AWS open-source tools** (no AWS account needed). This is how the demo video was recorded:

```bash
# 1. Run the Lambda handler inside the real Lambda runtime, using the
#    AWS Lambda Runtime Interface Emulator + AWS Lambda Python runtime client
pip install awslambdaric
curl -Lo aws-lambda-rie https://github.com/aws/aws-lambda-runtime-interface-emulator/releases/latest/download/aws-lambda-rie
chmod +x aws-lambda-rie
cd backend && ../aws-lambda-rie python3 -m awslambdaric app.handler     # listens on :8080

# 2. In another terminal: serve the UI and send /api/* to the emulator as Lambda Function URL events
LAMBDA_RIE=http://localhost:8080 python dev_server.py                     # open http://localhost:8000

# Check the infrastructure template with the AWS SAM CLI
sam validate --lint
```

With Docker installed you can use the SAM CLI end to end instead: `sam build && sam local start-api`.
Without `TABLE_NAME` the handler uses an in-memory store in place of DynamoDB.

**Tests:** `cd backend && python -m pytest -q` (49 tests).

**On AWS:**

```bash
sam deploy --guided                       # template.yaml: Lambda + Function URL + HTTP API + DynamoDB
# or, from AWS CloudShell, including Amplify Hosting for the UI:
git clone https://github.com/neeraj477/secret-santa-sorted.git && cd secret-santa-sorted && bash deploy.sh
```

`deploy.sh` creates the DynamoDB table, IAM role, Lambda function and Function URL, and the Amplify app, then prints the live URL. It's safe to re-run.

**Frontend source:** `cd web && npm install && npm run build` writes to `frontend/`.

## Project layout

```
template.yaml         AWS SAM template (Lambda, Function URL, HTTP API, DynamoDB)
backend/app.py        Lambda handler: routes, storage, permissions
backend/draw.py       Matching-based draw and dropout repair
backend/test_app.py   Tests: draw validity, fairness, dropout, concurrency, full API flow
backend/test_audit.py Regression tests for the engineering audit
web/                  Frontend source: React + AWS Cloudscape Design System (Vite)
frontend/             Built frontend that deploy.sh uploads to Amplify
deploy.sh             One-command AWS deploy
dev_server.py         Local server: UI + Lambda Function URL events (direct, or via the Lambda RIE)
```

## AI tools used

As the rules ask, we're listing these: we used **Claude (Anthropic)** as an AI coding assistant to help write the code, tests, deploy script and this writeup during the event.

## License

MIT
