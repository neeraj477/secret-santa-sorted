import React, { useEffect, useRef } from "react";
import "./winter.css";

const reduced = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

/** Full-page falling snow on a canvas behind the UI. Clicks pass through. */
export function Snowfall({ on, dark }) {
  const ref = useRef(null);
  useEffect(() => {
    if (!on || reduced()) return;
    const c = ref.current;
    const ctx = c.getContext("2d");
    let w, h, raf;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const resize = () => {
      w = c.width = innerWidth * dpr;
      h = c.height = innerHeight * dpr;
    };
    resize();
    addEventListener("resize", resize);
    const n = Math.round(Math.min(110, (innerWidth * innerHeight) / 14000));
    const flakes = Array.from({ length: n }, () => ({
      x: Math.random() * w, y: Math.random() * h,
      r: (Math.random() * 2.2 + 0.8) * dpr,
      s: (Math.random() * 0.6 + 0.35) * dpr,
      d: Math.random() * Math.PI * 2,
      o: Math.random() * 0.5 + 0.35,
    }));
    const color = dark ? "255,255,255" : "120,170,215";
    const tick = () => {
      ctx.clearRect(0, 0, w, h);
      for (const f of flakes) {
        f.d += 0.01;
        f.y += f.s;
        f.x += Math.sin(f.d) * 0.4 * dpr;
        if (f.y > h + 5) { f.y = -5; f.x = Math.random() * w; }
        ctx.beginPath();
        ctx.arc(f.x, f.y, f.r, 0, Math.PI * 2);
        ctx.fillStyle = `rgba(${color},${f.o})`;
        ctx.fill();
      }
      raf = requestAnimationFrame(tick);
    };
    tick();
    return () => { cancelAnimationFrame(raf); removeEventListener("resize", resize); };
  }, [on, dark]);
  if (!on) return null;
  return <canvas ref={ref} className="ss-snow" aria-hidden="true" />;
}

/** A snowflake glyph that drifts and spins, like the ones on the Winter Hacks page. */
export function Flake({ size = 28, style, delay = 0 }) {
  return (
    <svg className="ss-flake" style={{ width: size, height: size, animationDelay: `${delay}s`, ...style }} viewBox="0 0 24 24" aria-hidden="true">
      <g stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" fill="none">
        {[0, 60, 120].map((a) => (
          <g key={a} transform={`rotate(${a} 12 12)`}>
            <path d="M12 2v20" />
            <path d="M9.5 4.5 12 7l2.5-2.5M9.5 19.5 12 17l2.5 2.5" />
          </g>
        ))}
      </g>
    </svg>
  );
}

/** Snow drift sitting on top of a card. */
export function SnowCap({ children }) {
  return (
    <div className="ss-snowcap">
      <svg className="ss-snowcap-svg" viewBox="0 0 400 22" preserveAspectRatio="none" aria-hidden="true">
        <path d="M0 22V12c18-8 30 2 48-3s28-9 46-4 30 7 52 2 34-9 56-3 26 8 48 3 36-8 58-2 30 6 46 1 28-6 46-1v17z" />
      </svg>
      {children}
    </div>
  );
}

/** Winter hero banner used at the top of the home page. */
export function WinterHero({ title, children }) {
  return (
    <SnowCap>
      <div className="ss-hero">
        <Flake size={34} style={{ left: "6%", top: "18%" }} />
        <Flake size={22} style={{ left: "40%", top: "70%" }} delay={1.2} />
        <Flake size={40} style={{ right: "8%", top: "20%" }} delay={0.6} />
        <Flake size={18} style={{ right: "30%", top: "12%" }} delay={2} />
        <div className="ss-hero-gift" aria-hidden="true">🎁</div>
        <div className="ss-hero-kicker">Winter Hacks 2026 · Kaleshi_Coderz</div>
        <h1 className="ss-hero-title">{title}</h1>
        <div className="ss-hero-text">{children}</div>
      </div>
    </SnowCap>
  );
}

/** One-shot burst of snow and sparkles, e.g. when the giftee is revealed. */
export function Burst() {
  if (reduced()) return null;
  const bits = Array.from({ length: 26 }, (_, i) => {
    const a = (i / 26) * Math.PI * 2;
    const dist = 70 + Math.random() * 90;
    return { i, x: Math.cos(a) * dist, y: Math.sin(a) * dist - 20, ch: ["❄", "✦", "❅", "✧"][i % 4], d: Math.random() * 0.2 };
  });
  return (
    <div className="ss-burst" aria-hidden="true">
      {bits.map((b) => (
        <span key={b.i} style={{ "--x": `${b.x}px`, "--y": `${b.y}px`, animationDelay: `${b.d}s` }}>{b.ch}</span>
      ))}
    </div>
  );
}
