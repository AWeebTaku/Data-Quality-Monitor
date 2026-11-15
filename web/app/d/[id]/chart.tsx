"use client";
import { useState } from "react";

export type Point = { t: string; v: number | null };

const utc = (t: string) => new Date(t).toISOString().slice(0, 16).replace("T", " ") + " UTC";
const short = (t: string) => new Date(t).toISOString().slice(5, 16).replace("T", " ");

// One metric over the recent runs, oldest to newest. Hover, touch or focus a run: the headline switches to that run's value and
// time, with a crosshair and marker. Y axis shows the real min and max (rows start where the data starts, rates and counts at zero).
// `fmt` is exact (headline, hover); `tick` may be compact for axis labels. A run with no value (source unreadable) leaves a gap in the line. Drawn with SVG + positioned HTML, no chart library.
// Formatters live here, not in the caller: functions can't cross from a server component into a client one.
const compact = (n: number) => (n >= 10000 ? new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 }).format(n) : n.toLocaleString("en"));
const KINDS = {
  rows: { fmt: (n: number) => n.toLocaleString("en"), tick: compact, unit: "rows", zero: false },
  rate: { fmt: (n: number) => (n * 100).toFixed(1) + "%", tick: (n: number) => (n * 100).toFixed(0) + "%", unit: "", zero: true },
  count: { fmt: String, tick: String, unit: "", zero: true },
};

export default function Chart({ label, kind, points }: { label: string; kind: keyof typeof KINDS; points: Point[] }) {
  const { fmt, tick, unit, zero } = KINDS[kind];
  const [hover, setHover] = useState<number | null>(null);
  const n = points.length, vals = points.flatMap(p => (p.v === null ? [] : [p.v]));
  const last = n - 1, shown = hover ?? last;
  let hi = Math.max(...vals), lo = zero ? 0 : Math.min(...vals);
  if (!vals.length) { hi = 1; lo = 0; }
  const flat = hi === lo;
  const X = (i: number) => (n === 1 ? 50 : (i / (n - 1)) * 100);
  const Y = (v: number) => (flat ? 50 : 90 - ((v - lo) / (hi - lo)) * 80);
  const segs: [number, number][][] = [[]];
  points.forEach((p, i) => (p.v === null ? segs.push([]) : segs.at(-1)!.push([X(i), Y(p.v)])));
  const sp = points[shown], band = 100 / Math.max(n - 1, 1);
  const desc = (p: Point) => `${utc(p.t)}: ${p.v === null ? "source unreadable" : fmt(p.v) + (unit ? " " + unit : "")}`;

  return (
    <div className="stat">
      <div className="label">{label}</div>
      <div className="value">{sp?.v == null ? "-" : fmt(sp.v)}</div>
      <div className="when mut">{!sp ? "No data" : hover === null ? "Latest run" : sp.v === null ? `${short(sp.t)} UTC, source unreadable` : `${short(sp.t)} UTC`}</div>
      <div className="chart">
        <div className="plot" onPointerLeave={() => setHover(null)}>
          <span className="ytick" style={{ top: 0 }}>{vals.length ? tick(hi) : ""}</span>
          {!flat && <span className="ytick" style={{ bottom: 0 }}>{tick(lo)}</span>}
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            {hover !== null && <line x1={X(shown)} x2={X(shown)} y1="0" y2="100" className="cross" vectorEffect="non-scaling-stroke" />}
            {segs.filter(s => s.length > 1).map((s, k) => <polyline key={k} points={s.map(([x, y]) => `${x},${y}`).join(" ")} className="line" vectorEffect="non-scaling-stroke" />)}
          </svg>
          {points.map((p, i) => p.v !== null && (i === shown || (i === last && hover === null) || segs.some(s => s.length === 1 && s[0][0] === X(i))) &&
            <span key={`m${i}`} className="dot" style={{ left: `${X(i)}%`, top: `${Y(p.v)}%` }} />)}
          {points.map((p, i) => (
            <span key={i} className="hit" tabIndex={0} role="img" aria-label={desc(p)}
              style={{ left: `${Math.max(0, X(i) - band / 2)}%`, width: `${Math.min(100, X(i) + band / 2) - Math.max(0, X(i) - band / 2)}%` }}
              onPointerEnter={() => setHover(i)} onPointerDown={() => setHover(i)} onFocus={() => setHover(i)} onBlur={() => setHover(null)} />
          ))}
        </div>
        {n > 1 && <div className="xaxis mut"><span>{short(points[0].t)}</span><span>{short(points[last].t)} UTC</span></div>}
      </div>
    </div>
  );
}
