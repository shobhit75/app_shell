import { NextRequest, NextResponse } from "next/server";

import {
  createBackendToken,
  TRIPSPHERE_ROLES,
  verifyBackendToken,
  type TripSphereIdentity
} from "@/lib/session";

export const runtime = "nodejs";
const COOKIE_NAME = "ts_session";

function originIsSameSite(request: NextRequest): boolean {
  const origin = request.headers.get("origin");
  const host = request.headers.get("host");
  if (!origin || !host) return true;
  try {
    return new URL(origin).host === host;
  } catch {
    return false;
  }
}

function readIdentity(request: NextRequest): TripSphereIdentity | null {
  const token = request.cookies.get(COOKIE_NAME)?.value;
  return token ? verifyBackendToken(token) : null;
}

export async function GET(request: NextRequest) {
  const identity = readIdentity(request);
  if (!identity) {
    return NextResponse.json({ authenticated: false }, { status: 401, headers: { "Cache-Control": "no-store" } });
  }
  return NextResponse.json(
    { authenticated: true, identity },
    { headers: { "Cache-Control": "no-store" } }
  );
}

export async function POST(request: NextRequest) {
  if (!originIsSameSite(request)) {
    return NextResponse.json({ error: "Cross-origin session requests are not allowed." }, { status: 403 });
  }

  let body: { tenant?: string; userId?: string; role?: string };
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: "A valid JSON body is required." }, { status: 400 });
  }

  const tenant = body.tenant;
  const userId = typeof body.userId === "string" ? body.userId.trim() : "";
  const role = body.role;

  if (tenant !== "acme" && tenant !== "globex") {
    return NextResponse.json({ error: "Choose a supported synthetic tenant." }, { status: 400 });
  }
  if (!userId || userId.length < 2 || userId.length > 60 || !/^[a-zA-Z0-9._-]+$/.test(userId)) {
    return NextResponse.json({ error: "User ID must be 2–60 letters, numbers, dots, underscores or hyphens." }, { status: 400 });
  }
  if (typeof role !== "string" || !TRIPSPHERE_ROLES.includes(role as (typeof TRIPSPHERE_ROLES)[number])) {
    return NextResponse.json({ error: "Choose a role from the TripSphere demo role list." }, { status: 400 });
  }

  try {
    const identity: TripSphereIdentity = { tenant, userId, role: role as TripSphereIdentity["role"] };
    const token = createBackendToken(identity);
    const response = NextResponse.json({ authenticated: true, identity });
    response.cookies.set(COOKIE_NAME, token, {
      httpOnly: true,
      secure: process.env.NODE_ENV === "production",
      sameSite: "strict",
      path: "/",
      maxAge: 3600
    });
    response.headers.set("Cache-Control", "no-store");
    return response;
  } catch (error) {
    const message = error instanceof Error ? error.message : "Session could not be created.";
    return NextResponse.json({ error: message }, { status: 503 });
  }
}

export async function DELETE(request: NextRequest) {
  if (!originIsSameSite(request)) {
    return NextResponse.json({ error: "Cross-origin session requests are not allowed." }, { status: 403 });
  }
  const response = NextResponse.json({ authenticated: false });
  response.cookies.set(COOKIE_NAME, "", {
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "strict",
    path: "/",
    maxAge: 0
  });
  response.headers.set("Cache-Control", "no-store");
  return response;
}
