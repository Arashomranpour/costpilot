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

async function call<T>(path: string, body?: unknown): Promise<T> {
  let res: Response;
  for (let attempt = 0; ; attempt++) {
    res = await fetch(`/api/sessions${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body ?? {}),
    });
    // 429 and 503 mean the request was turned away before it changed anything, so retrying is safe.
    if ((res.status !== 429 && res.status !== 503) || attempt === 4) break;
    await new Promise((r) => setTimeout(r, 400 * 2 ** attempt * (0.5 + Math.random())));
  }
  if (res.status === 429 || res.status === 503) throw new Error("The demo is busy right now. Please try again in a moment.");
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new Error(typeof data?.detail === "string" ? data.detail : "Something went wrong. Please retry.");
  return data as T;
}

export const createSession = () => call<{ id: string; state: State }>("");
export const advance = (id: string, n: number) => call<State>(`/${id}/advance`, { n });
export const act = (id: string, type: string, feature?: string) => call<State>(`/${id}/actions`, { type, feature });
export const usd = (v: number) => v.toLocaleString("en-US", { style: "currency", currency: "USD" });
