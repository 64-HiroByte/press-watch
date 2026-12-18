import { createHash, timingSafeEqual } from "node:crypto";
import { type NextRequest, NextResponse } from "next/server";

const cacheControl = "private, no-store";
const burstCapacity = 10;
const millisecondsPerToken = 1_000;
const millisecondsPerSecond = 1_000;
let tokens = burstCapacity;
let lastRefilledAt: number | undefined;

function resolveAccess() {
  const mode = process.env.PRESSWATCH_WEB_ACCESS_MODE ?? "basic";
  if (mode === "public") return mode;
  if (mode !== "basic") return;

  const user = process.env.PRESSWATCH_BASIC_AUTH_USER;
  const password = process.env.PRESSWATCH_BASIC_AUTH_PASSWORD;
  if (!user?.trim() || user.includes(":") || !password?.trim()) return;
  return { user, password };
}

function hasValidCredentials(request: NextRequest, user: string, password: string) {
  const presented = request.headers.get("authorization")?.match(/^Basic +(\S+)$/i)?.[1];
  if (!presented) return false;
  const expected = Buffer.from(`${user}:${password}`, "utf8").toString("base64");
  return timingSafeEqual(
    createHash("sha256").update(presented).digest(),
    createHash("sha256").update(expected).digest(),
  );
}

export function proxy(request: NextRequest) {
  if (process.env.NODE_ENV !== "production") return NextResponse.next();

  const access = resolveAccess();
  const headers = { "Cache-Control": cacheControl };
  if (!access) {
    return new NextResponse("Service Unavailable", { status: 503, headers });
  }

  if (request.nextUrl.pathname === "/health") return new NextResponse("ok\n", { headers });

  if (access !== "public" && !hasValidCredentials(request, access.user, access.password)) {
    return new NextResponse("Unauthorized", {
      status: 401,
      headers: { ...headers, "WWW-Authenticate": 'Basic realm="PressWatch", charset="UTF-8"' },
    });
  }

  if (request.nextUrl.pathname === "/") {
    const now = performance.now();
    tokens = Math.min(
      burstCapacity,
      tokens + (now - (lastRefilledAt ?? now)) / millisecondsPerToken,
    );
    lastRefilledAt = now;
    if (tokens < 1) {
      const retryAfter = Math.ceil(((1 - tokens) * millisecondsPerToken) / millisecondsPerSecond);
      return new NextResponse("リクエストが集中しています。少し待ってから再試行してください。", {
        status: 429,
        headers: { ...headers, "Retry-After": String(retryAfter) },
      });
    }
    tokens -= 1;
  }

  const response = NextResponse.next();
  response.headers.set("Cache-Control", cacheControl);
  return response;
}
