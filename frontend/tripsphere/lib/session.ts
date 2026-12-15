import "server-only";

import { createHmac, timingSafeEqual } from "node:crypto";

export const TRIPSPHERE_ROLES = [
  "traveler",
  "property_manager",
  "booking_support_agent",
  "platform_administrator",
  "revenue_manager",
  "inventory_operator",
  "finance_agent",
  "compliance_auditor"
] as const;

export type TripSphereRole = (typeof TRIPSPHERE_ROLES)[number];

export type TripSphereIdentity = {
  tenant: "acme" | "globex";
  userId: string;
  role: TripSphereRole;
};

type TokenPayload = {
  t: "acme" | "globex";
  u: string;
  r: TripSphereRole;
  exp: number;
};

function secret(): string {
  const value = process.env.TRIPSPHERE_AUTH_SECRET;
  if (!value || value.length < 32) {
    throw new Error("TRIPSPHERE_AUTH_SECRET must be configured with at least 32 characters.");
  }
  return value;
}

export function createBackendToken(identity: TripSphereIdentity): string {
  const payload: TokenPayload = {
    t: identity.tenant,
    u: identity.userId,
    r: identity.role,
    exp: Math.floor(Date.now() / 1000) + 3600
  };
  const encoded = Buffer.from(JSON.stringify(payload), "utf8").toString("base64url");
  const signature = createHmac("sha256", secret()).update(encoded).digest("base64url");
  return encoded + "." + signature;
}

export function verifyBackendToken(token: string): TripSphereIdentity | null {
  try {
    const parts = token.split(".");
    if (parts.length !== 2) return null;

    const expected = createHmac("sha256", secret()).update(parts[0]).digest("base64url");
    const actualBuffer = Buffer.from(parts[1]);
    const expectedBuffer = Buffer.from(expected);
    if (actualBuffer.length !== expectedBuffer.length) return null;
    if (!timingSafeEqual(actualBuffer, expectedBuffer)) return null;

    const payload = JSON.parse(Buffer.from(parts[0], "base64url").toString("utf8")) as TokenPayload;
    if (payload.exp <= Math.floor(Date.now() / 1000)) return null;
    if (payload.t !== "acme" && payload.t !== "globex") return null;
    if (!TRIPSPHERE_ROLES.includes(payload.r)) return null;
    if (typeof payload.u !== "string" || payload.u.length < 2 || payload.u.length > 60) return null;

    return { tenant: payload.t, userId: payload.u, role: payload.r };
  } catch {
    return null;
  }
}
