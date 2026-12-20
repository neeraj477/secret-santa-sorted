const API = (window.API_BASE || "/api").replace(/\/$/, "");

export async function api(method, path, body) {
  const res = await fetch(API + path, {
    method,
    headers: { "content-type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || "Something went wrong. Please try again.");
  return data;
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
