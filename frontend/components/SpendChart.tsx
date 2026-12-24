import { useState } from "react";
import { usd } from "@/lib/api";

const W = 720, H = 260, L = 48, R = 14, T = 12, B = 28;

function niceStep(max: number) {
  const raw = max / 4, mag = 10 ** Math.floor(Math.log10(raw));
  return [1, 2, 5, 10].map((m) => m * mag).find((s) => s >= raw)!;
}

export default function SpendChart({ series }: { series: [number, number, number][] }) {
  const [hover, setHover] = useState<number | null>(null);
  if (series.length < 2) return <p className="empty">Start the traffic to see spend build up.</p>;

  const xMax = series[series.length - 1][0];
  const step = niceStep(Math.max(...series.map((p) => Math.max(p[1], p[2])), 0.01));
  const yMax = step * Math.ceil(Math.max(...series.map((p) => Math.max(p[1], p[2])), 0.01) / step);
  const x = (v: number) => L + (v / xMax) * (W - L - R);
  const y = (v: number) => H - B - (v / yMax) * (H - T - B);
  const line = (k: 1 | 2) => series.map((p, i) => `${i ? "L" : "M"}${x(p[0]).toFixed(1)},${y(p[k]).toFixed(1)}`).join("");
  const ticks = Array.from({ length: Math.round(yMax / step) + 1 }, (_, i) => i * step);
  const at = hover === null ? null : series[Math.min(hover, series.length - 1)];

  const move = (e: React.PointerEvent<SVGSVGElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    const target = (((e.clientX - box.left) / box.width) * W - L) / (W - L - R) * xMax;
    let best = 0;
    series.forEach((p, i) => { if (Math.abs(p[0] - target) < Math.abs(series[best][0] - target)) best = i; });
    setHover(best);
  };
  const key = (e: React.KeyboardEvent) => {
    const d = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!d) return;
    e.preventDefault();
    setHover((h) => Math.max(0, Math.min(series.length - 1, (h ?? series.length - 1) + d)));
  };

  return (
    <div className="chart">
      <div className="legend">
        <span><i className="key without" />Without CostPilot</span>
        <span><i className="key with" />With CostPilot, testing included</span>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" tabIndex={0}
        aria-label={`Total spend after ${xMax} requests: ${usd(series[series.length - 1][1])} with CostPilot, ${usd(series[series.length - 1][2])} without. Use arrow keys to read values.`}
        onPointerMove={move} onPointerLeave={() => setHover(null)} onKeyDown={key} onBlur={() => setHover(null)}>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={L} x2={W - R} y1={y(t)} y2={y(t)} className="grid" />
            <text x={L - 8} y={y(t) + 4} textAnchor="end">${t < 10 && step < 1 ? t.toFixed(2) : t.toLocaleString("en-US")}</text>
          </g>
        ))}
        <text x={L} y={H - 8}>0</text>
        <text x={W - R} y={H - 8} textAnchor="end">{xMax.toLocaleString("en-US")} requests</text>
        <path d={line(2)} className="line without" />
        <path d={line(1)} className="line with" />
        {at && (
          <g>
            <line x1={x(at[0])} x2={x(at[0])} y1={T} y2={H - B} className="cross" />
            <circle cx={x(at[0])} cy={y(at[2])} r={4.5} className="dot without" />
            <circle cx={x(at[0])} cy={y(at[1])} r={4.5} className="dot with" />
          </g>
        )}
      </svg>
      {at && (
        <div className="tip" style={x(at[0]) > W / 2 ? { right: `${100 - (x(at[0]) / W) * 100 + 2}%` } : { left: `${(x(at[0]) / W) * 100 + 2}%` }}>
          <div>{at[0].toLocaleString("en-US")} requests</div>
          <div><i className="key without" /><b>{usd(at[2])}</b> without</div>
          <div><i className="key with" /><b>{usd(at[1])}</b> with</div>
        </div>
      )}
      <details>
        <summary>View as table</summary>
        <table>
          <thead><tr><th>Requests</th><th>Without</th><th>With</th></tr></thead>
          <tbody>
            {series.filter((_, i) => i % Math.ceil(series.length / 10) === 0 || i === series.length - 1).map((p) => (
              <tr key={p[0]}><td>{p[0].toLocaleString("en-US")}</td><td>{usd(p[2])}</td><td>{usd(p[1])}</td></tr>
            ))}
          </tbody>
        </table>
      </details>
    </div>
  );
}
