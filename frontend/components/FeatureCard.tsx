import { Feature, usd } from "@/lib/api";

const pts = (v: number) => `${v >= 0 ? "+" : "−"}${Math.abs(v * 100).toFixed(1)} pts`;
const MARK = { testing: "◌ Testing", proven: "✓ Proven safe", rejected: "✕ Refused" };

export default function FeatureCard({ f, busy, onAct }: {
  f: Feature; busy: boolean; onAct: (type: string, feature: string) => void;
}) {
  const saved = f.costWithout ? 1 - f.cost / f.costWithout : 0;
  const switched = f.serving !== "large";
  const refused = f.tests.every((t) => t.verdict === "rejected");
  return (
    <article className="card feature">
      <header>
        <h3>{f.label}</h3>
        <span className="model">{f.serving} model</span>
      </header>
      <p className="muted">
        {usd(f.cost)} spent, {usd(f.costWithout)} without
        {f.requests > 0 && <> · <b>{saved >= 0 ? `${(saved * 100).toFixed(0)}% saved` : `${(-saved * 100).toFixed(0)}% extra for testing`}</b></>}
      </p>
      <ul>
        {f.tests.map((t) => (
          <li key={t.model}>
            <div className="row">
              <span>{t.model}</span>
              <span className={`verdict ${t.verdict}`}>{MARK[t.verdict]}</span>
            </div>
            <div className="bar" role="progressbar" aria-label={`Evidence for ${t.model} model`} aria-valuenow={Math.round(t.progress * 100)}
              aria-valuemin={0} aria-valuemax={100}><i style={{ width: `${t.progress * 100}%` }} /></div>
            <small>{t.n ? `${pts(t.difference)} vs large, ${t.n} paired requests` : "Waiting for traffic"}</small>
          </li>
        ))}
      </ul>
      <footer>
        {f.offer && <button className="primary" disabled={busy} onClick={() => onAct("apply", f.id)}>Switch to {f.offer}</button>}
        {switched && <>
          <span className="muted">Live audits: {f.audits}</span>
          <button disabled={busy || f.drift} onClick={() => onAct("drift", f.id)}>{f.drift ? "Degraded, watching…" : "Secretly degrade it"}</button>
        </>}
        {!switched && !f.offer && <span className="muted">{refused ? "Staying on large: nothing cheaper is good enough." : f.tests.some((t) => t.verdict === "proven") ? "Checking whether the cheaper small model is safe too" : "Collecting evidence"}</span>}
      </footer>
    </article>
  );
}
