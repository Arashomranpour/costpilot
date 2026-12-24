import { useAuth, UserButton } from "@clerk/nextjs";
import Head from "next/head";
import { useCallback, useEffect, useRef, useState } from "react";
import FeatureCard from "@/components/FeatureCard";
import LiveAgent from "@/components/LiveAgent";
import SpendChart from "@/components/SpendChart";
import Welcome from "@/components/Welcome";
import { act, advance, GetToken, openSession, State, usd } from "@/lib/api";

const REQUESTS_PER_TICK = 150, TICK_MS = 1000;
const ICON: Record<string, string> = {
  proven: "✓", applied: "→", rejected: "✕", stopped: "■", rollback: "↩", drift: "!", agent: "▶", start: "•",
};

function hint(s: State | null, running: boolean) {
  if (!s || !s.requests) return "Start the traffic. Cheaper models will shadow every request.";
  if (s.done) return "The demo limit was reached. Reset to play again.";
  const degraded = s.features.find((f) => f.drift);
  if (degraded) return `${degraded.label} was degraded. Watch the audits catch it and roll back.`;
  const offer = s.features.find((f) => f.offer);
  if (offer) return `${offer.label}: the ${offer.offer} model is proven safe. Switch it.`;
  if (!running) return "Traffic is paused.";
  if (!s.agent) return "Now release a runaway agent and see how far it gets.";
  if (s.features.some((f) => f.serving !== "large")) return "Secretly degrade a switched model to test the rollback.";
  return "Collecting evidence. Nothing switches until it is proven.";
}

function Dashboard({ getToken }: { getToken: GetToken }) {
  const [s, setS] = useState<State | null>(null);
  const [running, setRunning] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // One request at a time, so an older response can never overwrite a newer one.
  const queue = useRef<Promise<unknown>>(Promise.resolve());

  const send = useCallback((fn: () => Promise<State>) => {
    const next = queue.current.then(async () => {
      try {
        setS(await fn());
        setError(null);
      } catch (e) {
        setError(e instanceof Error ? e.message : "Something went wrong.");
        setRunning(false);
      }
    });
    queue.current = next;
    return next;
  }, []);

  const token = useRef(getToken);
  token.current = getToken;
  const open = useCallback((fresh: boolean) => {
    setRunning(false);
    return send(() => openSession(token.current, fresh));
  }, [send]);

  useEffect(() => { void open(false); }, [open]);

  const ready = s !== null;
  const done = s?.done ?? false;
  useEffect(() => {
    if (!running || !ready || done) return;
    let live = true, timer: ReturnType<typeof setTimeout>;
    const tick = async () => {
      if (!live) return;
      if (!document.hidden) await send(() => advance(token.current, REQUESTS_PER_TICK));
      if (live) timer = setTimeout(tick, TICK_MS);
    };
    void tick();
    return () => { live = false; clearTimeout(timer); };
  }, [running, ready, done, send]);

  const onAct = async (type: string, feature?: string) => {
    if (!ready) return;
    setBusy(true);
    await send(() => act(token.current, type, feature));
    setBusy(false);
  };

  const saved = s ? s.without - s.spend : 0;
  const agentLive = !!s?.agent?.running;
  return (
    <>
        <section className="controls" aria-label="Demo controls">
          <button className="primary" disabled={!ready || done} onClick={() => setRunning(!running)}>{running ? "Pause traffic" : "Start traffic"}</button>
          <button disabled={!running || busy || agentLive} onClick={() => onAct("runaway")}>Release a runaway agent</button>
          <button disabled={busy} onClick={() => open(true)}>Reset</button>
          <p aria-live="polite">{hint(s, running)}</p>
        </section>
        {error && <p className="error" role="alert">{error}</p>}

        <section className="stats">
          <div className="card hero">
            <span>Net saving</span>
            <strong>{usd(Math.abs(saved))}{saved < 0 && " extra"}</strong>
            <small>{s && s.without > 0
              ? saved >= 0 ? `${((saved / s.without) * 100).toFixed(0)}% lower bill after testing costs. ${usd(saved - s.agentSaving)} from model switches, ${usd(s.agentSaving)} from the stopped agent` : "Paying for evidence first; savings follow the switches"
              : "Testing costs are always subtracted"}</small>
          </div>
          <div className="card"><span>Spend with CostPilot</span><strong>{usd(s?.spend ?? 0)}</strong><small>of which testing {usd(s?.breakdown.testing ?? 0)}</small></div>
          <div className="card"><span>Correct answers</span><strong>{s?.requests ? `${(s.accuracy * 100).toFixed(1)}%` : "–"}</strong><small>{s?.requests ? `${(s.accuracyWithout * 100).toFixed(1)}% if always on large` : "Compared with always using large"}</small></div>
          <div className="card"><span>Runaway agent</span>
            <strong>{!s?.agent ? "None" : s.agent.stopped ? "■ Stopped" : "▶ Running"}</strong>
            <small>{!s?.agent ? "Release one to test the guard" : `${usd(s.agent.spent)} spent${s.agent.stopped ? s.agent.stopped === "loop" ? ", loop detected" : ", budget reached" : ""}`}</small></div>
        </section>

        <section className="split">
          <div className="card"><h2>Total spend</h2><SpendChart series={s?.series ?? []} /></div>
          <div className="card log">
            <h2>Decision log</h2>
            <p className="muted">{s?.ledgerValid === false ? "✕ Hash chain broken" : "✓ Hash chain verified"}</p>
            <ol>{s?.ledger.map((e) => (
              <li key={e.i} className={e.kind}><span aria-hidden>{ICON[e.kind]}</span><div>{e.text}<small>Request {e.at.toLocaleString("en-US")} · {e.hash.slice(0, 10)}</small></div></li>
            ))}</ol>
          </div>
        </section>

        <h2>AI features</h2>
        <section className="features">{s?.features.map((f) => <FeatureCard key={f.id} f={f} busy={busy} onAct={onAct} />)}</section>

        <section className="card how">
          <h2>How the proof works</h2>
          <p>Cheaper models answer copies of real requests, and each answer is compared with the large model’s. A switch is
            offered only when a sequential test shows the cheaper model is not more than {((s?.margin ?? 0.05) * 100).toFixed(0)} points
            worse. The test stays valid however often you look at it, and the chance of approving any unsafe switch in the first
            round of tests is kept below 5%, provided the grader is right and traffic stays similar. After a switch, one request in five is
            audited, because traffic and models change.</p>
        </section>
    </>
  );
}

function Workspace({ getToken }: { getToken: GetToken }) {
  const [tab, setTab] = useState<"simulation" | "live">("simulation");
  const [groqKey, setGroqKey] = useState<string | null>(null); // memory only: gone on refresh or sign-out
  return (
    <>
      <nav className="tabs" aria-label="Demo mode">
        <button aria-pressed={tab === "simulation"} onClick={() => setTab("simulation")}>Simulation<small>Simulated models, prices and traffic</small></button>
        <button aria-pressed={tab === "live"} onClick={() => setTab("live")}>Live agent<small>Real models, synthetic tickets, your Groq key</small></button>
      </nav>
      {tab === "simulation" ? <Dashboard getToken={getToken} /> : <LiveAgent getToken={getToken} groqKey={groqKey} setGroqKey={setGroqKey} />}
    </>
  );
}

export default function Home() {
  const { isLoaded, isSignedIn, userId, getToken } = useAuth();
  return (
    <>
      <Head><title>CostPilot: cut AI spend, prove quality held</title></Head>
      <main>
        <header className="top">
          <div>
            <h1>CostPilot</h1>
            <p>Cuts AI spend, and proves quality held before it switches anything.</p>
          </div>
          <div className="account">
            {isSignedIn ? <UserButton /> : <span className="badge">Simulation and live agent</span>}
          </div>
        </header>
        {/* The key gives each account a clean dashboard if someone switches user. */}
        {isSignedIn ? <Workspace key={userId} getToken={getToken} /> : <Welcome loading={!isLoaded} />}
        <footer className="foot">CostPilot by Alex Omra</footer>
      </main>
    </>
  );
}
