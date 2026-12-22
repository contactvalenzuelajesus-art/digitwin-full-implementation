import { cookies } from "next/headers";
import { NextResponse } from "next/server";

export const ACCESS_COOKIE = "dt_access";
export const REFRESH_COOKIE = "dt_refresh";

const WORKER_INTERNAL_URL = (process.env.WORKER_INTERNAL_URL || "http://localhost:8080").replace(/\/+$/, "");

export function workerUrl(path: string): string {
  const normalized = path.startsWith("/") ? path : `/${path}`;
  return `${WORKER_INTERNAL_URL}${normalized}`;
}

export function setAuthCookies(
  res: NextResponse,
  tokens: { access_token: string; refresh_token: string; expires_in: number }
): void {
  const isProd = process.env.NODE_ENV === "production";
  res.cookies.set(ACCESS_COOKIE, tokens.access_token, {
    httpOnly: true,
    secure: isProd,
    sameSite: "lax",
    path: "/",
    maxAge: tokens.expires_in,
  });
  res.cookies.set(REFRESH_COOKIE, tokens.refresh_token, {
    httpOnly: true,
    secure: isProd,
    sameSite: "lax",
    path: "/",
    maxAge: 60 * 60 * 24 * 30,
  });
}

export function clearAuthCookies(res: NextResponse): void {
  const isProd = process.env.NODE_ENV === "production";
  res.cookies.set(ACCESS_COOKIE, "", { httpOnly: true, secure: isProd, sameSite: "lax", path: "/", maxAge: 0 });
  res.cookies.set(REFRESH_COOKIE, "", { httpOnly: true, secure: isProd, sameSite: "lax", path: "/", maxAge: 0 });
}

export function isSameOrigin(req: Request): boolean {
  const origin = req.headers.get("origin");
  if (!origin) return true;
  try {
    const originUrl = new URL(origin);
    const reqUrl = new URL(req.url);
    return originUrl.host === reqUrl.host;
  } catch {
    return false;
  }
}

export interface TokenPayload {
  access_token: string;
  refresh_token: string;
  expires_in: number;
  user: Record<string, unknown>;
}

export async function refreshWithCookie(): Promise<TokenPayload | null> {
  const refreshToken = cookies().get(REFRESH_COOKIE)?.value;
  if (!refreshToken) return null;
  const res = await fetch(workerUrl("/v1/auth/refresh"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: refreshToken }),
    cache: "no-store",
  });
  if (!res.ok) return null;
  return (await res.json()) as TokenPayload;
}
