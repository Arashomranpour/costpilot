export type Test = {
  model: string;
  verdict: "testing" | "proven" | "rejected";
  n: number;
  progress: number;
  difference: number;
};
export type Feature = {
  id: string; label: string; serving: string; offer: string | null; drift: boolean;
  requests: number; cost: number; costWithout: number; audits: number; tests: Test[];
};
export type State = {
  requests: number; done: boolean; spend: number; without: number; agentSaving: number;
  breakdown: { serving: number; testing: number; agents: number };
  accuracy: number; accuracyWithout: number; margin: number;
  features: Feature[];
  series: [number, number, number][];
  agent: { stopped: string | null; spent: number; calls: number; running: boolean } | null;
  ledger: { i: number; at: number; kind: string; text: string; hash: string }[];
  ledgerValid: boolean;
};

export type GetToken = () => Promise<string | null>;

export type LiveRun = {
  role: "large" | "small"; model: string; trace: { call: string; result: string }[]; calls: number; tokens: number;
  ms: number; cost: number; decision: string | null; done: boolean; stopped: "loop" | "budget" | "calls" | null;
};
export type Live = {
  ticket: { number: number; text: string; scenario: "normal" | "broken"; answer: string | null } | null;
  active: boolean; runs: LiveRun[]; tickets: number;
  ok: { large: number; small: number }; cost: { large: number; small: number };
  evidence: { verdict: "testing" | "proven" | "rejected"; progress: number; difference: number };
  wait: number | null;
};

export class ApiError extends Error {
  constructor(message: string, readonly status: number) { super(message); }
}

async function call<T>(getToken: GetToken, path: string, body: unknown, groqKey?: string): Promise<T> {
  let res: Response;
  for (let attempt = 0; ; attempt++) {
    const token = await getToken(); // Clerk tokens live for a minute, so ask for a current one every time
    if (!token) throw new Error("Please sign in again.");
    res = await fetch(`/api${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}`, ...(groqKey && { "X-Groq-Key": groqKey }) },
      body: JSON.stringify(body),
    });
    // 429 and 503 mean the request was turned away before it changed anything, so retrying is safe.
    if ((res.status !== 429 && res.status !== 503) || attempt === 4) break;
    await new Promise((r) => setTimeout(r, 400 * 2 ** attempt * (0.5 + Math.random())));
  }
  if (res.status === 429 || res.status === 503) throw new Error("The demo is busy right now. Please try again in a moment.");
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(typeof data?.detail === "string" ? data.detail : "Something went wrong. Please retry.", res.status);
  return data as T;
}

export const openSession = (t: GetToken, fresh: boolean) => call<State>(t, "/session", { fresh });
export const advance = (t: GetToken, n: number) => call<State>(t, "/session/advance", { n });
export const act = (t: GetToken, type: string, feature?: string) => call<State>(t, "/session/actions", { type, feature });
export const checkKey = (t: GetToken, key: string) => call<{ ok: true }>(t, "/live/key", {}, key);
export const openLive = (t: GetToken, fresh: boolean) => call<Live>(t, "/live", { fresh });
export const startLive = (t: GetToken, scenario: "normal" | "broken") => call<Live>(t, "/live/start", { scenario });
export const stepLive = (t: GetToken, key: string) => call<Live>(t, "/live/step", {}, key);
export const usd = (v: number) => v.toLocaleString("en-US", { style: "currency", currency: "USD" });
