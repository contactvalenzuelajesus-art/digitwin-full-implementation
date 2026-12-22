"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

export default function AuthNav() {
  const router = useRouter();
  const [email, setEmail] = useState<string | null>(null);

  useEffect(() => {
    fetch("/api/auth/me", { credentials: "same-origin", cache: "no-store" })
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => setEmail(data?.user?.email ?? null))
      .catch(() => setEmail(null));
  }, []);

  async function handleSignOut() {
    await fetch("/api/auth/logout", { method: "POST", credentials: "same-origin" });
    setEmail(null);
    router.push("/login");
    router.refresh();
  }

  return (
    <div className="flex items-center gap-4 text-sm">
      <Link href="/">Home</Link>
      <Link href="/agents">Agents</Link>
      <Link href="/radar">Radar</Link>
      <Link href="/tasks">Tasks</Link>
      {email ? (
        <button onClick={handleSignOut} className="rounded border px-2 py-1 text-xs">
          Sign out ({email})
        </button>
      ) : (
        <Link href="/login" className="rounded bg-slate-900 px-3 py-1 text-xs text-white">
          Sign in
        </Link>
      )}
    </div>
  );
}
