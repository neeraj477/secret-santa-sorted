import { useEffect } from "react";

const API = (window.API_BASE || "/api").replace(/\/$/, "");
const TIMEOUT_MS = 15000;
const RETRIES = 2;

export function newKey() {
  if (window.crypto?.randomUUID) return crypto.randomUUID();
  const b = new Uint8Array(16);
  crypto.getRandomValues(b);
  return Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
}

class HttpError extends Error {
  constructor(status, msg) {
    super(msg);
    this.status = status;
  }
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/**
 * Call the API.
 *  - token: sent in a header, never in the URL (keeps it out of logs and history)
 *  - key:   idempotency key; reuse the same key when retrying the same action
 * Every request times out after 15 s. Network failures, timeouts, 429 and 5xx
 * are retried with backoff. That's safe because every write is idempotent on
 * the server (same key, or naturally idempotent), so a retry can't duplicate.
 */
export async function api(method, path, body, { token, key } = {}) {
  const headers = { "content-type": "application/json" };
  if (token) headers["x-ss-token"] = token;
  if (key) headers["idempotency-key"] = key;
  let lastErr;
  for (let attempt = 0; attempt <= RETRIES; attempt++) {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), TIMEOUT_MS);
    try {
      const res = await fetch(API + path, {
        method,
        headers,
        body: body ? JSON.stringify(body) : undefined,
        signal: ctrl.signal,
        cache: "no-store",
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok) return data;
      const err = new HttpError(res.status, data.error || "Something went wrong. Please try again.");
      if (res.status !== 429 && res.status < 500) throw err; // client errors: don't retry
      lastErr = err;
    } catch (e) {
      if (e instanceof HttpError && e.status < 500 && e.status !== 429) throw e;
      lastErr =
        e.name === "AbortError"
          ? new HttpError(0, "The server took too long to answer. Check your connection and try again.")
          : e instanceof HttpError
          ? e
          : new HttpError(0, "Can't reach the server. Check your internet connection and try again.");
    } finally {
      clearTimeout(timer);
    }
    if (attempt < RETRIES) await sleep(400 * 2 ** attempt + Math.random() * 300);
  }
  throw lastErr;
}

/** Re-run `fn` every `ms` while `active`, and whenever the tab becomes visible again. */
export function usePoll(fn, ms, active, deps = []) {
  useEffect(() => {
    if (!active) return;
    const tick = () => { if (document.visibilityState === "visible") fn(); };
    const id = setInterval(tick, ms);
    const onVis = () => document.visibilityState === "visible" && fn();
    document.addEventListener("visibilitychange", onVis);
    window.addEventListener("focus", onVis);
    return () => {
      clearInterval(id);
      document.removeEventListener("visibilitychange", onVis);
      window.removeEventListener("focus", onVis);
    };
  }, [active, ms, ...deps]); // eslint-disable-line
}

export const rupees = (n) => "₹" + Number(n).toLocaleString("en-IN");
export const niceDate = (d) =>
  d ? new Date(d + "T00:00:00").toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : "";
export const lines = (s) => s.split("\n").map((x) => x.trim()).filter(Boolean);
export const base = () => location.href.split("#")[0];

export function store(key, val) {
  try {
    if (val === undefined) return JSON.parse(localStorage.getItem(key) || "null");
    localStorage.setItem(key, JSON.stringify(val));
  } catch {
    return null;
  }
}
export function myGroups() {
  return store("ss-groups") || {};
}
export function remember(gid, entry, keepMe = true) {
  const all = myGroups();
  const prev = all[gid] || {};
  const next = { ...prev, ...entry };
  if (keepMe && prev.me) next.me = prev.me;
  all[gid] = next;
  store("ss-groups", all);
}
export function setTitle(t) {
  document.title = t ? `${t} · Secret Santa, Sorted` : "Secret Santa, Sorted";
}
