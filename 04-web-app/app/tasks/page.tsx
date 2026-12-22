"use client";

import { useEffect, useState } from "react";
import { workerFetch } from "@/lib/api";

interface Task {
  id: string;
  title: string;
  status: string;
  requires_approval: boolean;
  attempt_count?: number;
  max_attempts?: number;
  error: string | null;
}

export default function TasksPage() {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState("");

  async function load() {
    try {
      setError("");
      const data = await workerFetch<{ tasks: Task[] }>("/tasks");
      setTasks(data.tasks);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  useEffect(() => { load(); }, []);

  async function approve(id: string) {
    setBusyId(id);
    setError("");
    try {
      await workerFetch(`/tasks/${id}/approve`, { method: "POST" });
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusyId(null);
    }
  }

  async function cancel(id: string) {
    setBusyId(id);
    setError("");
    try {
      await workerFetch(`/tasks/${id}/cancel`, { method: "POST" });
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusyId(null);
    }
  }

  return (
    <section className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">Tasks & Approvals</h1>
        <button onClick={load} className="rounded border bg-white px-3 py-1.5 text-sm">Refresh</button>
      </div>
      {error && <p className="rounded bg-red-50 p-3 text-sm text-red-700">{error}</p>}

      <div className="space-y-3">
        {tasks.length === 0 && <p className="text-sm text-slate-500">No tasks found.</p>}
        {tasks.map((t) => (
          <div key={t.id} className="flex items-center justify-between rounded-lg border bg-white p-4">
            <div>
              <div className="font-semibold">{t.title}</div>
              <div className="text-xs text-slate-500">
                Status: {t.status}
                {typeof t.attempt_count === "number" && ` • Attempts: ${t.attempt_count}/${t.max_attempts ?? 3}`}
              </div>
              {t.error && <div className="mt-1 text-xs text-red-600">{t.error}</div>}
            </div>
            <div className="flex gap-2">
              {t.status === "waiting_for_approval" && (
                <button
                  disabled={busyId === t.id}
                  onClick={() => approve(t.id)}
                  className="rounded bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white disabled:opacity-50"
                >
                  Approve
                </button>
              )}
              {(t.status === "pending" || t.status === "waiting_for_approval") && (
                <button
                  disabled={busyId === t.id}
                  onClick={() => cancel(t.id)}
                  className="rounded border px-3 py-1.5 text-xs disabled:opacity-50"
                >
                  Cancel
                </button>
              )}
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}
