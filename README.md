# 🎁 Secret Santa, Sorted

**Winter Hacks 2026 · Team Kaleshi_Coderz (Neeraj Mahajan, Simran Kumari)**

**Live app:** LIVE_URL_PLACEHOLDER  
**Demo video:** VIDEO_URL_PLACEHOLDER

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

**Locally** (no AWS account needed, uses an in-memory store):

```bash
python dev_server.py        # then open http://localhost:8000
# to change the UI: cd web && npm install && npm run build   (writes to frontend/)
cd backend && python -m pytest -q
```

**On AWS** (from AWS CloudShell):

```bash
git clone https://github.com/neeraj477/secret-santa-sorted.git
cd secret-santa-sorted && bash deploy.sh
```

The script creates the DynamoDB table, IAM role, Lambda function and Function URL, and the Amplify app, then prints the live URL. It's safe to re-run.

## Project layout

```
backend/app.py        Lambda handler: routes, storage, permissions
backend/draw.py       Matching-based draw and dropout repair
backend/test_app.py   Tests: draw validity, impossible rules, dropout, full API flow
web/                  Frontend source: React + AWS Cloudscape Design System (Vite)
frontend/             Built frontend that deploy.sh uploads to Amplify
deploy.sh             One-command AWS deploy
dev_server.py         Local server that runs the same Lambda handler
```

## AI tools used

As the rules ask, we're listing these: we used **Claude (Anthropic)** as an AI coding assistant to help write the code, tests, deploy script and this writeup during the event.

## License

MIT
