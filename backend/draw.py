"""Constrained Secret Santa draw and late-dropout repair.

The draw is a perfect matching in a bipartite graph: givers on the left,
receivers on the right, and an edge giver -> receiver only when that pairing
is allowed (not yourself, not an excluded pair such as a couple, not last
year's match). A perfect matching exists exactly when a valid draw exists, so
we never loop forever on an impossible set of rules, and we can tell the
organiser who is blocking the draw when there is none.
"""
import random


def allowed_map(member_ids, exclusions):
    """exclusions: iterable of (a, b) pairs; treated as symmetric."""
    blocked = {m: {m} for m in member_ids}
    for a, b in exclusions:
        if a in blocked and b in blocked:
            blocked[a].add(b)
            blocked[b].add(a)
    return {m: [r for r in member_ids if r not in blocked[m]] for m in member_ids}


def _try_kuhn(giver, allowed, match_r, seen):
    for r in allowed[giver]:
        if r in seen:
            continue
        seen.add(r)
        if r not in match_r or _try_kuhn(match_r[r], allowed, match_r, seen):
            match_r[r] = giver
            return True
    return False


def draw(member_ids, exclusions, rng=None):
    """Return (assignment, problems).

    assignment maps giver -> receiver, or None when no valid draw exists.
    problems lists human-readable reasons when the draw is impossible.
    """
    rng = rng or random.SystemRandom()
    members = list(member_ids)
    if len(members) < 3:
        return None, ["You need at least 3 people for a Secret Santa."]

    allowed = allowed_map(members, exclusions)
    stuck = [m for m in members if not allowed[m]]
    if stuck:
        return None, [f"{m} is excluded from everyone." for m in stuck]

    # Shuffle so every draw is different; try the most constrained givers first.
    for m in members:
        rng.shuffle(allowed[m])
    order = members[:]
    rng.shuffle(order)
    order.sort(key=lambda m: len(allowed[m]))

    match_r = {}
    unmatched = []
    for g in order:
        if not _try_kuhn(g, allowed, match_r, set()):
            unmatched.append(g)
    if unmatched:
        return None, [
            "No valid draw with these rules. Try removing an exclusion that involves: "
            + ", ".join(unmatched)
        ]
    # The matching proves a valid draw exists, but which one it finds depends on
    # the search order, so some draws would come up more often than others.
    # For a fair draw we sample uniformly instead.
    return _uniform_draw(members, allowed, {g: r for r, g in match_r.items()}, rng), []


REJECTION_TRIES = 20000


def _uniform_draw(members, allowed, fallback, rng):
    """Pick uniformly at random among all valid draws.

    Rejection sampling: shuffle the receivers and keep the first shuffle that
    breaks no rule. Every valid draw is exactly equally likely. For normal
    groups a valid shuffle turns up within a few tries (about 1 in 3 shuffles
    is a valid derangement). Only for extremely constrained groups do we fall
    back to randomising the known-valid matching with rule-preserving swaps.
    """
    ok = {m: set(allowed[m]) for m in members}
    receivers = members[:]
    for _ in range(REJECTION_TRIES):
        rng.shuffle(receivers)
        if all(r in ok[g] for g, r in zip(members, receivers)):
            return dict(zip(members, receivers))
    a = dict(fallback)
    n = len(members)
    for _ in range(400 * n):
        if rng.random() < 0.5:  # swap two givers' receivers
            g1, g2 = rng.sample(members, 2)
            if a[g2] in ok[g1] and a[g1] in ok[g2]:
                a[g1], a[g2] = a[g2], a[g1]
        else:  # rotate three givers' receivers
            g1, g2, g3 = rng.sample(members, 3)
            if a[g2] in ok[g1] and a[g3] in ok[g2] and a[g1] in ok[g3]:
                a[g1], a[g2], a[g3] = a[g2], a[g3], a[g1]
    return a


def repair_after_dropout(assignment, leaver, member_ids, exclusions, rng=None):
    """Remove `leaver` and fix the draw while changing as few people as possible.

    Returns (new_assignment, changed_givers, method). changed_givers are the
    people whose match changed and who must be told. Nobody else's match moves,
    so the secret stays a secret for everyone else.
    """
    rng = rng or random.SystemRandom()
    remaining = [m for m in member_ids if m != leaver]
    allowed = {m: set(v) for m, v in allowed_map(remaining, exclusions).items()}

    new = {g: r for g, r in assignment.items() if g != leaver}
    santa = next(g for g, r in assignment.items() if r == leaver)
    orphan = assignment[leaver]  # the person who has lost their Santa

    # 1. Hand the leaver's giftee straight to the leaver's Santa. One change.
    if orphan in allowed.get(santa, ()):
        new[santa] = orphan
        return new, [santa], "handover"

    # 2. Swap with one other giver A: santa -> A's giftee, A -> orphan. Two changes.
    others = [g for g in remaining if g != santa]
    rng.shuffle(others)
    for a in others:
        b = new[a]
        if b in allowed[santa] and orphan in allowed[a]:
            new[santa] = b
            new[a] = orphan
            return new, [santa, a], "swap"

    # 3. Last resort: a fresh draw for the remaining group.
    fresh, problems = draw(remaining, exclusions, rng)
    if fresh is None:
        return None, [], "impossible: " + "; ".join(problems)
    changed = [g for g in remaining if fresh[g] != assignment.get(g)]
    return fresh, changed, "redraw"


def is_valid(assignment, member_ids, exclusions):
    members = set(member_ids)
    if set(assignment) != members or set(assignment.values()) != members:
        return False
    allowed = allowed_map(list(member_ids), exclusions)
    return all(r in allowed[g] for g, r in assignment.items())
