"use client";

import Link from "next/link";
import { useState } from "react";
import { workerFetch } from "@/lib/api";

interface ChatEntry {
  role: "user" | "assistant";
  text: string;
  taskId?: string | null;
  taskStatus?: string | null;
}

export default function Home() {
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [messages, setMessages] = useState<ChatEntry[]>([]);

  async function sendMessage(e: React.FormEvent) {
    e.preventDefault();
    const text = input.trim();
    if (!text || loading) return;
    setInput("");
    setMessages((prev) => [...prev, { role: "user", text }]);
    setLoading(true);
    try {
      const res = await workerFetch<{
        reply: string;
        task_id?: string | null;
        task_status?: string | null;
      }>("/chat", {
        method: "POST",
        body: JSON.stringify({ text, channel: "web" }),
      });
      setMessages((prev) => [
        ...prev,
        { role: "assistant", text: res.reply, taskId: res.task_id, taskStatus: res.task_status },
      ]);
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        { role: "assistant", text: `Error: ${(err as Error).message}` },
      ]);
    } finally {
      setLoading(false);
    }
  }

  return (
    <section className="space-y-8">
      <div>
        <h1 className="text-3xl font-bold">DigiTwin Dashboard</h1>
        <p className="mt-2 text-slate-600">Delegate tasks, configure agents, and approve consequential actions.</p>
      </div>

      <div className="rounded-lg border bg-white p-5 shadow-sm">
        <h2 className="font-semibold text-slate-800">Assistant Console</h2>
        <div className="mt-4 max-h-80 space-y-3 overflow-y-auto">
          {messages.length === 0 && (
            <p className="text-sm text-slate-400">
              Sign in via <Link href="/login" className="underline">/login</Link>, then try: &ldquo;Check https://example.com&rdquo; or &ldquo;Send an email to carlos@example.com&rdquo;
            </p>
          )}
          {messages.map((m, idx) => (
            <div key={idx} className={`rounded-md p-3 text-sm ${m.role === "user" ? "bg-slate-900 text-white" : "bg-slate-100 text-slate-900"}`}>
              <p>{m.text}</p>
              {m.taskId && (
                <p className="mt-1 text-xs opacity-75">
                  Task {m.taskId.slice(0, 8)} — Status: {m.taskStatus}
                </p>
              )}
            </div>
          ))}
        </div>
        <form onSubmit={sendMessage} className="mt-4 flex gap-2">
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Instruct DigiTwin..."
            className="flex-1 rounded-md border px-3 py-2 text-sm"
          />
          <button
            type="submit"
            disabled={loading}
            className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
          >
            {loading ? "Sending..." : "Send"}
          </button>
        </form>
      </div>

      <ul className="grid gap-3 sm:grid-cols-3">
        <li className="rounded-lg border bg-white p-4"><Link href="/agents" className="font-medium">Agents →</Link><p className="text-sm text-slate-500">Create and configure agents.</p></li>
        <li className="rounded-lg border bg-white p-4"><Link href="/radar" className="font-medium">Radar →</Link><p className="text-sm text-slate-500">Monitor configured signals.</p></li>
        <li className="rounded-lg border bg-white p-4"><Link href="/tasks" className="font-medium">Tasks →</Link><p className="text-sm text-slate-500">Approve and inspect tasks.</p></li>
      </ul>
    </section>
  );
}
