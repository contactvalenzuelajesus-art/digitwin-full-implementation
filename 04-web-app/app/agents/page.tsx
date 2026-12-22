"use client";

import { useEffect, useState } from "react";
import { workerFetch } from "@/lib/api";

interface Agent {
  id: string;
  kind: string;
  name: string;
  instructions: string;
  enabled: boolean;
}

export default function AgentsPage() {
  const [agents, setAgents] = useState<Agent[]>([]);
  const [name, setName] = useState("");
  const [kind, setKind] = useState("personal_assistant");
  const [instructions, setInstructions] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  async function load() {
    try {
      setError("");
      const data = await workerFetch<{ agents: Agent[] }>("/agents");
      setAgents(data.agents);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  useEffect(() => { load(); }, []);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim() || submitting) return;
    setError("");
    setSubmitting(true);
    try {
      await workerFetch("/agents", {
        method: "POST",
        body: JSON.stringify({ kind, name: name.trim(), instructions }),
      });
      setName("");
      setInstructions("");
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="space-y-6">
      <h1 className="text-2xl font-bold">Specialized Agents</h1>
      {error && <p className="rounded bg-red-50 p-3 text-sm text-red-700">{error}</p>}

      <form onSubmit={handleCreate} className="space-y-3 rounded-lg border bg-white p-4">
        <div className="grid gap-3 sm:grid-cols-2">
          <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Agent Name (e.g., Travel Concierge)" className="rounded border px-3 py-2 text-sm" />
          <select value={kind} onChange={(e) => setKind(e.target.value)} className="rounded border px-3 py-2 text-sm">
            <option value="personal_assistant">Personal Assistant</option>
            <option value="finance">Finance Agent</option>
            <option value="travel">Travel Agent</option>
            <option value="shopping">Shopping Agent</option>
            <option value="scheduling">Scheduling Agent</option>
          </select>
        </div>
        <input value={instructions} onChange={(e) => setInstructions(e.target.value)} placeholder="Instructions & approval rules..." className="w-full rounded border px-3 py-2 text-sm" />
        <button type="submit" disabled={submitting} className="rounded bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-50">
          {submitting ? "Creating..." : "Create Agent"}
        </button>
      </form>

      <div className="space-y-2">
        {agents.map((a) => (
          <div key={a.id} className="rounded-lg border bg-white p-4">
            <div className="flex items-center justify-between">
              <span className="font-semibold">{a.name}</span>
              <span className="rounded bg-slate-100 px-2 py-0.5 text-xs">{a.kind}</span>
            </div>
            {a.instructions && <p className="mt-1 text-sm text-slate-600">{a.instructions}</p>}
          </div>
        ))}
      </div>
    </section>
  );
}
