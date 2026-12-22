"use client";

import { useEffect, useState } from "react";
import { workerFetch } from "@/lib/api";

interface Watch {
  id: string;
  kind: string;
  target: Record<string, unknown>;
  trigger_rule: Record<string, unknown>;
  cadence_cron?: string;
  active: boolean;
  next_run_at?: string | null;
  last_run_at?: string | null;
  last_result: Record<string, unknown> | null;
}

export default function RadarPage() {
  const [watches, setWatches] = useState<Watch[]>([]);
  const [url, setUrl] = useState("");
  const [keyword, setKeyword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  async function load() {
    try {
      setError("");
      const data = await workerFetch<{ watches: Watch[] }>("/radar");
      setWatches(data.watches);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  useEffect(() => { load(); }, []);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    const trimmedUrl = url.trim();
    if (!trimmedUrl || submitting) return;
    if (!trimmedUrl.startsWith("http://") && !trimmedUrl.startsWith("https://")) {
      setError("Please enter a valid http:// or https:// URL.");
      return;
    }
    setError("");
    setSubmitting(true);
    try {
      await workerFetch("/radar", {
        method: "POST",
        body: JSON.stringify({
          kind: "url_keyword_watch",
          target: { url: trimmedUrl },
          trigger_rule: { contains: keyword.trim() },
        }),
      });
      setUrl("");
      setKeyword("");
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="space-y-6">
      <h1 className="text-2xl font-bold">Proactive Radar</h1>
      {error && <p className="rounded bg-red-50 p-3 text-sm text-red-700">{error}</p>}

      <form onSubmit={handleCreate} className="flex flex-col gap-3 rounded-lg border bg-white p-4 sm:flex-row">
        <input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://example.com/product" className="flex-1 rounded border px-3 py-2 text-sm" />
        <input value={keyword} onChange={(e) => setKeyword(e.target.value)} placeholder="Trigger keyword (e.g., In Stock)" className="rounded border px-3 py-2 text-sm" />
        <button type="submit" disabled={submitting} className="rounded bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-50">
          {submitting ? "Adding..." : "Add Watch"}
        </button>
      </form>

      <div className="space-y-2">
        {watches.map((w) => (
          <div key={w.id} className="rounded-lg border bg-white p-4 text-sm">
            <div className="flex items-center justify-between">
              <span className="font-semibold">{w.kind}</span>
              <span className="text-xs text-slate-500">{w.cadence_cron ?? "*/5 * * * *"}</span>
            </div>
            <div className="text-slate-600">Target: {JSON.stringify(w.target)} | Rule: {JSON.stringify(w.trigger_rule)}</div>
            {w.last_result && <div className="mt-1 text-xs text-slate-500">Last result: {JSON.stringify(w.last_result)}</div>}
          </div>
        ))}
      </div>
    </section>
  );
}
