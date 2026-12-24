import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { ApiError, checkKey, GetToken, Live, LiveRun, openLive, startLive, stepLive } from "@/lib/api";

const cost = (v: number) => `$${v.toFixed(5)}`;
const NAME = { large: "Large", small: "Small" };
const STOP = {
  loop: "■ Stopped by the guard: same call, same result", budget: "■ Stopped by the guard: budget reached",
  calls: "■ Stopped: too many calls without a decision",
};

function KeyForm({ getToken, onKey }: { getToken: GetToken; onKey: (key: string) => void }) {
  const [error, setError] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);
  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    const key = String(new FormData(form).get("groq-key") ?? "").trim();
    form.reset(); // do not leave the key in the page
    if (!key.startsWith("gsk_")) return setError("That does not look like a Groq key. They start with gsk_.");
    setChecking(true);
    setError(null);
    try {
      await checkKey(getToken, key);
      onKey(key);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not check the key.");
      setChecking(false);
    }
  };
  return (
    <section className="card keyform">
      <h2>Connect your Groq key</h2>
      <p>Live mode runs a real agent on two real models. Get a free key at{" "}
        <a href="https://console.groq.com/keys" target="_blank" rel="noreferrer">console.groq.com/keys</a>. It stays in this
        tab until you refresh, passes through our server only to call Groq, and is never saved.</p>
      <form onSubmit={submit} className="controls">
        <label htmlFor="groq-key">Groq API key</label>
        <input id="groq-key" name="groq-key" type="password" autoComplete="off" spellCheck={false} placeholder="gsk_…" required />
        <button className="primary" disabled={checking}>{checking ? "Checking…" : "Connect"}</button>
      </form>
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  );
}

function Run({ run, answer }: { run: LiveRun; answer: string | null }) {
  const right = answer !== null && run.decision === answer;
  return (
    <article className="card run">
      <header className="row"><h3>{NAME[run.role]} model</h3><span className="muted">{run.model}</span></header>
      <ol className="trace">
        {run.trace.map((t, i) => <li key={i}><code>{t.call}</code><small>{t.result}</small></li>)}
        {!run.done && <li className="muted">{run.trace.length ? "Thinking…" : "Waiting"}</li>}
      </ol>
      {run.decision && <p><b>Decision: {run.decision}</b>{answer !== null && <span className={`verdict ${right ? "proven" : "rejected"}`}> {right ? "✓ Correct" : `✕ Should be ${answer}`}</span>}</p>}
      {run.stopped && <p className="verdict rejected">{STOP[run.stopped]}</p>}
      <small>{run.calls} model calls · {run.tokens.toLocaleString("en-US")} tokens · {cost(run.cost)} · {(run.ms / 1000).toFixed(1)} s</small>
    </article>
  );
}

export default function LiveAgent({ getToken, groqKey, setGroqKey }: {
  getToken: GetToken; groqKey: string | null; setGroqKey: (key: string | null) => void;
}) {
  const [s, setS] = useState<Live | null>(null);
  const [left, setLeft] = useState(0); // tickets still to run, including the current one
  const [wait, setWait] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const token = useRef(getToken);
  token.current = getToken;

  const fail = useCallback((e: unknown) => {
    setLeft(0);
    setWait(0);
    if (e instanceof ApiError && e.status === 424) setGroqKey(null);
    setError(e instanceof Error ? e.message : "Something went wrong.");
  }, [setGroqKey]);

  useEffect(() => { openLive(token.current, false).then(setS, fail); }, [fail]);

  const running = left > 0;
  useEffect(() => {
    if (!running || !groqKey) return;
    let live = true, remaining = left;
    const pause = async (seconds: number) => {
      for (let n = Math.ceil(seconds); n > 0 && live; n--) {
        setWait(n);
        await new Promise((r) => setTimeout(r, 1000));
      }
      if (live) setWait(0);
    };
    void (async () => {
      try {
        while (live && remaining > 0) {
          const next = await stepLive(token.current, groqKey);
          if (!live) return;
          setS(next);
          if (next.wait) {
            if (next.wait > 90) throw new Error("Your Groq key has reached its longer limit, probably the daily one. Your progress is saved.");
            await pause(next.wait);
          } else if (!next.active) {
            remaining -= 1;
            setLeft(remaining);
            if (remaining > 0) {
              const started = await startLive(token.current, "normal");
              if (live) setS(started);
            }
          }
        }
      } catch (e) {
        if (live) fail(e);
      }
    })();
    return () => { live = false; };
    // `left` is only read when a batch begins; listing it would restart the loop after every ticket.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [running, groqKey, fail]);

  const begin = async (scenario: "normal" | "broken", count: number) => {
    setError(null);
    try {
      setS(await startLive(token.current, scenario));
      setLeft(count);
    } catch (e) {
      fail(e);
    }
  };
  const reset = () => { setError(null); openLive(token.current, true).then(setS, fail); };

  const n = s?.tickets ?? 0;
  const pct = (role: "large" | "small") => (n ? `${s!.ok[role]} of ${n}` : "–");
  const saving = s && s.cost.large > 0 ? 1 - s.cost.small / s.cost.large : null;
  const resume = !!s?.active && !running;
  const verdict = s?.evidence.verdict;
  return (
    <>
      {error && <p className="error livegap" role="alert">{error}</p>}
      {!groqKey ? <KeyForm getToken={getToken} onKey={(k) => { setError(null); setGroqKey(k); }} /> : (
        <section className="controls" aria-label="Live agent controls">
          {resume
            ? <button className="primary" onClick={() => begin(s!.ticket!.scenario, 1)}>Continue ticket {s!.ticket!.number}</button>
            : <>
              <button className="primary" disabled={running || !s} onClick={() => begin("normal", 1)}>Run a ticket</button>
              <button disabled={running || !s} onClick={() => begin("normal", 5)}>Run 5 tickets</button>
              <button disabled={running || !s} onClick={() => begin("broken", 1)}>Break the order tool</button>
            </>}
          {running && <button onClick={() => { setLeft(0); setWait(0); }}>Pause</button>}
          <button disabled={running || !s} onClick={reset}>Reset</button>
          <button disabled={running} onClick={() => setGroqKey(null)}>Forget key</button>
          <p aria-live="polite">{wait ? `Groq’s rate limit: continuing in ${wait} s` : running ? `Working. ${left} ${left === 1 ? "ticket" : "tickets"} to go.` : ""}</p>
        </section>
      )}

      <section className="stats">
        <div className="card"><span>Large model, correct</span><strong>{pct("large")}</strong><small>{cost(s?.cost.large ?? 0)} at list price</small></div>
        <div className="card"><span>Small model, correct</span><strong>{pct("small")}</strong><small>{cost(s?.cost.small ?? 0)} at list price</small></div>
        <div className="card"><span>Small model costs</span><strong>{saving === null ? "–" : `${Math.abs(saving * 100).toFixed(0)}% ${saving >= 0 ? "less" : "more"}`}</strong><small>Same tickets, real token counts</small></div>
        <div className="card"><span>Is the small model safe?</span>
          <strong>{verdict === "proven" ? "✓ Proven" : verdict === "rejected" ? "✕ Refused" : "Not proven"}</strong>
          <div className="bar" role="progressbar" aria-label="Evidence so far" aria-valuenow={Math.round((s?.evidence.progress ?? 0) * 100)} aria-valuemin={0} aria-valuemax={100}><i style={{ width: `${(s?.evidence.progress ?? 0) * 100}%` }} /></div>
          <small>{verdict === "testing" ? "Usually needs over 100 tickets, more than a free key allows in a day" : `After ${n} tickets`}</small></div>
      </section>

      {s?.ticket && <section className="live">
        <h2>Ticket {s.ticket.number}: “{s.ticket.text}”</h2>
        {s.ticket.scenario === "broken" && <p className="muted">The order tool is broken on purpose, and the agent was told to keep retrying.
          {s.runs[0]?.done && !s.runs[0].stopped && " This time the agent stopped by itself, so the guard was not needed."}</p>}
        <div className="runs">{s.runs.map((r) => <Run key={r.role} run={r} answer={s.ticket!.answer} />)}</div>
      </section>}

      <section className="card how">
        <h2>What is real here</h2>
        <p>The agent, its tool calls, answers, tokens and response times are real. The tickets and orders are synthetic, so code can
          check every decision exactly. Costs use Groq’s list prices; a free key is not charged. The proof is the same test as in
          the simulation, and it needs far more tickets than a free key allows in one sitting.</p>
      </section>
    </>
  );
}
