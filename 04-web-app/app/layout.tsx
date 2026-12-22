import "./globals.css";
import Link from "next/link";
import type { ReactNode } from "react";
import AuthNav from "@/components/AuthNav";

export const metadata = {
  title: "DigiTwin",
  description: "AI personal execution assistant",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-slate-50 text-slate-900">
        <header className="border-b bg-white">
          <div className="mx-auto flex max-w-5xl items-center justify-between px-6 py-4">
            <Link href="/" className="font-bold">DigiTwin</Link>
            <AuthNav />
          </div>
        </header>
        <main className="mx-auto max-w-5xl px-6 py-10">{children}</main>
      </body>
    </html>
  );
}
