/**
 * GitHub Actions cron body (Node 20).
 * 1. Reaps stuck 'processing' tasks via /internal/reap-stuck-tasks.
 * 2. Queries /internal/find-due-jobs and triggers /internal/wake.
 */
const { MANUS_WORKER_URL, MANUS_WORKER_TOKEN } = process.env;
if (!MANUS_WORKER_URL || !MANUS_WORKER_TOKEN) {
  throw new Error("Missing MANUS_WORKER_URL or MANUS_WORKER_TOKEN");
}

const baseUrl = MANUS_WORKER_URL.replace(/\/+$/, "");

async function main(): Promise<void> {
  const headers = { authorization: `Bearer ${MANUS_WORKER_TOKEN}` };

  const reap = await fetch(`${baseUrl}/internal/reap-stuck-tasks`, {
    method: "POST",
    headers,
  });
  if (!reap.ok) throw new Error(`reap-stuck-tasks failed: ${reap.status} ${await reap.text()}`);
  const reapSummary = (await reap.json()) as { requeued?: number; failed?: number };
  console.log(
    `Reaper: requeued=${reapSummary.requeued ?? 0}, failed=${reapSummary.failed ?? 0}.`
  );

  const due = await fetch(`${baseUrl}/internal/find-due-jobs`, { headers });
  if (!due.ok) throw new Error(`find-due-jobs failed: ${due.status} ${await due.text()}`);
  const data = (await due.json()) as { jobs?: unknown[] };
  const jobs = data.jobs ?? [];
  if (jobs.length === 0) {
    console.log("No due jobs.");
    return;
  }
  const wake = await fetch(`${baseUrl}/internal/wake`, {
    method: "POST",
    headers: { ...headers, "content-type": "application/json" },
    body: JSON.stringify({ jobs }),
  });
  if (!wake.ok) throw new Error(`wake failed: ${wake.status} ${await wake.text()}`);
  const summary = (await wake.json()) as {
    accepted?: number;
    rejected?: number;
    failed?: number;
  };
  console.log(
    `Wake result for ${jobs.length} job(s): accepted=${summary.accepted ?? 0}, rejected=${summary.rejected ?? 0}, failed=${summary.failed ?? 0}.`
  );
}

main().catch((err) => {
  console.error("radar cron failed:", err);
  process.exitCode = 1;
});
