/** Cloudflare Worker cron alternative (reaper + due job wakeup). */
export interface Env {
  MANUS_WORKER_URL: string;
  MANUS_WORKER_TOKEN: string;
}

export default {
  async scheduled(_event: ScheduledEvent, env: Env): Promise<void> {
    const baseUrl = env.MANUS_WORKER_URL.replace(/\/+$/, "");
    const headers = { authorization: `Bearer ${env.MANUS_WORKER_TOKEN}` };

    const reap = await fetch(`${baseUrl}/internal/reap-stuck-tasks`, {
      method: "POST",
      headers,
    });
    if (!reap.ok) throw new Error(`reap-stuck-tasks failed: ${reap.status}`);

    const due = await fetch(`${baseUrl}/internal/find-due-jobs`, { headers });
    if (!due.ok) throw new Error(`find-due-jobs failed: ${due.status}`);
    const data = (await due.json()) as { jobs?: unknown[] };
    const jobs = data.jobs ?? [];
    if (jobs.length === 0) return;

    const wake = await fetch(`${baseUrl}/internal/wake`, {
      method: "POST",
      headers: { ...headers, "content-type": "application/json" },
      body: JSON.stringify({ jobs }),
    });
    if (!wake.ok) throw new Error(`wake failed: ${wake.status}`);
  },
};
