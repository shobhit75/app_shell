import { NextRequest, NextResponse } from "next/server";

import { verifyBackendToken } from "@/lib/session";

export const runtime = "nodejs";
type RouteContext = { params: Promise<{ path: string[] }> };

async function proxy(request: NextRequest, context: RouteContext) {
  const token = request.cookies.get("ts_session")?.value;
  if (!token || !verifyBackendToken(token)) {
    return NextResponse.json({ error: { code: "session_required", message: "Choose a demo persona to continue." } }, { status: 401 });
  }

  const parts = (await context.params).path;
  if (!parts.length || parts[0] !== "v1" || parts.some((part) => part === "." || part === ".." || part.includes("\\"))) {
    return NextResponse.json({ error: { code: "invalid_path", message: "This API path is not available." } }, { status: 404 });
  }

  const base = process.env.TRIPSPHERE_API_URL?.replace(/\/+$/, "");
  if (!base) {
    return NextResponse.json({ error: { code: "api_not_configured", message: "TripSphere API URL is not configured." } }, { status: 503 });
  }

  const upstreamUrl = new URL(base + "/" + parts.map(encodeURIComponent).join("/"));
  upstreamUrl.search = request.nextUrl.search;

  const headers = new Headers({
    Authorization: "Bearer " + token,
    Accept: "application/json"
  });
  const contentType = request.headers.get("content-type");
  const correlationId = request.headers.get("x-correlation-id");
  const idempotencyKey = request.headers.get("idempotency-key");
  if (contentType) headers.set("Content-Type", contentType);
  if (correlationId) headers.set("X-Correlation-ID", correlationId);
  if (idempotencyKey) headers.set("Idempotency-Key", idempotencyKey);

  try {
    const upstream = await fetch(upstreamUrl, {
      method: request.method,
      headers,
      body: request.method === "GET" || request.method === "HEAD" ? undefined : await request.text(),
      cache: "no-store",
      redirect: "manual"
    });
    const responseHeaders = new Headers({
      "Cache-Control": "no-store",
      "Content-Type": upstream.headers.get("content-type") || "application/json"
    });
    const upstreamCorrelation = upstream.headers.get("x-correlation-id");
    if (upstreamCorrelation) responseHeaders.set("X-Correlation-ID", upstreamCorrelation);
    return new NextResponse(await upstream.arrayBuffer(), {
      status: upstream.status,
      headers: responseHeaders
    });
  } catch {
    return NextResponse.json(
      { error: { code: "upstream_unavailable", message: "TripSphere could not reach its API. Retry in a moment." } },
      { status: 502 }
    );
  }
}

export async function GET(request: NextRequest, context: RouteContext) {
  return proxy(request, context);
}

export async function POST(request: NextRequest, context: RouteContext) {
  return proxy(request, context);
}

export async function DELETE(request: NextRequest, context: RouteContext) {
  return proxy(request, context);
}
