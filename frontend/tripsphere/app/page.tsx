"use client";

import { useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";

type Role =
  | "traveler"
  | "property_manager"
  | "booking_support_agent"
  | "platform_administrator"
  | "revenue_manager"
  | "inventory_operator"
  | "finance_agent"
  | "compliance_auditor";

type Identity = { tenant: "acme" | "globex"; userId: string; role: Role };
type RoomType = { room_type_id: string; name: string; max_guests: number; rate_paise: number };
type Property = {
  property_id: string;
  name: string;
  city: string;
  address: string;
  rating: number;
  room_types: RoomType[];
};
type ToolTask = {
  agent?: string;
  status?: string;
  plan?: { tool?: string; args?: Record<string, unknown> };
  tool_result?: { status?: string; result?: Record<string, unknown>; approval_id?: string };
  approval_id?: string;
  answer?: string;
};
type AgentRun = {
  run_id?: string;
  status?: string;
  answer?: string;
  approval_id?: string;
  tasks?: ToolTask[];
  error?: string;
  warnings?: string[];
};
type Approval = {
  id: string;
  tool: string;
  args: Record<string, unknown>;
  proposed_by: string;
  proposed_at: string;
  status: string;
};
type PendingAction = {
  runId: string;
  approvalId: string;
  tool: string;
  proposer: Identity;
  approverRole: "property_manager" | "finance_agent";
  note: string;
};

const ROLE_LABELS: Record<Role, string> = {
  traveler: "Traveler",
  property_manager: "Property manager",
  booking_support_agent: "Booking support",
  platform_administrator: "Platform administrator",
  revenue_manager: "Revenue manager",
  inventory_operator: "Inventory operator",
  finance_agent: "Finance agent",
  compliance_auditor: "Compliance auditor"
};

const NAV = [
  { id: "discover", label: "Discover stays", icon: "⌕" },
  { id: "trips", label: "My trips", icon: "▤" },
  { id: "approvals", label: "Approvals", icon: "✓" },
  { id: "assistant", label: "Travel assistant", icon: "✳" }
] as const;
type Tab = (typeof NAV)[number]["id"];

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (init?.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const response = await fetch(url, {
    ...init,
    cache: "no-store",
    headers
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    const message =
      payload?.error?.message ||
      payload?.error ||
      payload?.detail ||
      "The request could not be completed.";
    throw new Error(typeof message === "string" ? message : JSON.stringify(message));
  }
  return payload as T;
}

function getTask(run: AgentRun | null, tool: string): ToolTask | undefined {
  return run?.tasks?.find((task) => task.plan?.tool === tool);
}

function getToolResult(run: AgentRun | null, tool: string): Record<string, unknown> | null {
  const task = getTask(run, tool);
  if (task?.tool_result?.result) return task.tool_result.result;
  return null;
}

function currency(paise: number): string {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0
  }).format(paise / 100);
}

function dateLabel(date: string): string {
  if (!date) return "—";
  return new Intl.DateTimeFormat("en-IN", { day: "2-digit", month: "short", year: "numeric" }).format(new Date(date + "T00:00:00"));
}

function ErrorNote({ children }: { children: ReactNode }) {
  return <div className="error-note" role="alert">{children}</div>;
}

function SuccessNote({ children }: { children: ReactNode }) {
  return <div className="success-note" role="status">{children}</div>;
}

export default function TripSpherePage() {
  const [tab, setTab] = useState<Tab>("discover");
  const [identity, setIdentity] = useState<Identity>({
    tenant: "acme",
    userId: "traveler-demo",
    role: "traveler"
  });
  const [authenticated, setAuthenticated] = useState(false);
  const [properties, setProperties] = useState<Property[]>([]);
  const [city, setCity] = useState("Bhopal");
  const [guests, setGuests] = useState(2);
  const [checkIn, setCheckIn] = useState("2027-02-10");
  const [checkOut, setCheckOut] = useState("2027-02-12");
  const [reservationId, setReservationId] = useState("RSV-DEMO-1001");
  const [reservation, setReservation] = useState<Record<string, unknown> | null>(null);
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [pending, setPending] = useState<PendingAction | null>(null);
  const [latestHold, setLatestHold] = useState<string>("");
  const [question, setQuestion] = useState("What is the standard check-in time for Bhopal?");
  const [answer, setAnswer] = useState<Record<string, unknown> | null>(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  const roleCanApprove = identity.role === "property_manager" ||
    identity.role === "platform_administrator" ||
    identity.role === "finance_agent";
  const roleNote = useMemo(() => ROLE_LABELS[identity.role], [identity.role]);

  async function setSession(nextIdentity: Identity): Promise<void> {
    await requestJson("/api/session", {
      method: "POST",
      body: JSON.stringify(nextIdentity)
    });
    setIdentity(nextIdentity);
    setAuthenticated(true);
    setError("");
    setMessage("Demo persona ready: " + ROLE_LABELS[nextIdentity.role] + ".");
  }

  async function switchToProposer(proposer: Identity): Promise<void> {
    await setSession(proposer);
  }

  useEffect(() => {
    let active = true;
    requestJson<{ authenticated: boolean; identity?: Identity }>("/api/session")
      .then((result) => {
        if (!active || !result.authenticated || !result.identity) return;
        setIdentity(result.identity);
        setAuthenticated(true);
      })
      .catch(() => undefined);
    return () => { active = false; };
  }, []);

  async function runAgent(prompt: string): Promise<AgentRun> {
    return requestJson<AgentRun>("/api/backend/v1/agent/runs", {
      method: "POST",
      body: JSON.stringify({ question: prompt })
    });
  }

  async function searchProperties() {
    if (!authenticated) return;
    setBusy("search");
    setError("");
    setMessage("");
    try {
      const run = await runAgent("Find properties in " + city + " for " + guests + " guests");
      const result = getToolResult(run, "search_properties");
      const found = Array.isArray(result?.properties) ? result.properties as Property[] : [];
      setProperties(found);
      if (!found.length) setMessage(run.answer || "No matching synthetic properties were found.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Property search failed.");
    } finally {
      setBusy("");
    }
  }

  async function checkAvailability(property: Property, room: RoomType) {
    setBusy("availability-" + room.room_type_id);
    setError("");
    setMessage("");
    try {
      const prompt = "Check availability at " + property.property_id + " room " + room.room_type_id +
        " from " + checkIn + " to " + checkOut + " for " + guests + " guests";
      const run = await runAgent(prompt);
      const result = getToolResult(run, "check_availability");
      if (!result) throw new Error(run.answer || "The availability result was not returned.");
      const available = Boolean(result.available);
      setMessage(
        (available ? "Available" : "No rooms available") + " · " +
        String(result.nights) + " nights · " + currency(Number(result.total_paise || 0)) +
        (result.available_units !== undefined ? " · " + String(result.available_units) + " unit(s) left" : "")
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : "Availability check failed.");
    } finally {
      setBusy("");
    }
  }

  async function startWrite(prompt: string, tool: string, approverRole: "property_manager" | "finance_agent") {
    if (!authenticated) return;
    setBusy("action");
    setError("");
    setMessage("");
    try {
      const proposer = identity;
      const run = await runAgent(prompt);
      const task = getTask(run, tool);
      const approvalId = task?.approval_id || run.approval_id || task?.tool_result?.approval_id;
      if (run.status !== "awaiting_approval" || !run.run_id || !approvalId) {
        if (run.status === "succeeded") {
          setMessage(run.answer || "The request was processed.");
          const result = getToolResult(run, tool);
          if (result?.hold_id) setLatestHold(String(result.hold_id));
          if (result?.reservation_id) setReservationId(String(result.reservation_id));
          return;
        }
        throw new Error(run.answer || run.error || "No approval request was created. No booking change was made.");
      }
      setPending({
        runId: run.run_id,
        approvalId,
        tool,
        proposer,
        approverRole,
        note: "Approval required before the booking state changes."
      });
      const switching = { ...proposer, role: approverRole, userId: approverRole + "-demo" };
      await setSession(switching);
      setTab("approvals");
      setMessage("Approval request created. The demo has switched to a separate approver identity.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "The action could not be prepared.");
    } finally {
      setBusy("");
    }
  }

  async function loadApprovals() {
    if (!authenticated || !roleCanApprove) {
      setApprovals([]);
      return;
    }
    setBusy("approvals");
    setError("");
    try {
      const result = await requestJson<{ approvals: Approval[] }>("/api/backend/v1/approvals?status=pending");
      setApprovals(result.approvals || []);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load approvals.");
    } finally {
      setBusy("");
    }
  }

  async function approvePending(approval: Approval) {
    if (!pending || approval.id !== pending.approvalId) {
      setError("This demo flow can resume only the pending action created in this browser session.");
      return;
    }
    setBusy("approve");
    setError("");
    setMessage("");
    try {
      await requestJson("/api/backend/v1/approvals/" + approval.id + "/approve", {
        method: "POST",
        body: JSON.stringify({ rationale: "Reviewed the synthetic booking details in the TripSphere demo." })
      });
      await switchToProposer(pending.proposer);
      const resumed = await requestJson<AgentRun>("/api/backend/v1/agent/runs/" + pending.runId + "/resume", {
        method: "POST"
      });
      const result = getToolResult(resumed, pending.tool);
      if (pending.tool === "create_inventory_hold" && result?.hold_id) {
        setLatestHold(String(result.hold_id));
        setMessage("Inventory hold approved. Hold " + String(result.hold_id) + " is active for 15 minutes.");
      } else if (pending.tool === "confirm_reservation" && result?.reservation_id) {
        setReservationId(String(result.reservation_id));
        setMessage("Sandbox reservation confirmed: " + String(result.reservation_id) + ".");
      } else if (pending.tool === "cancel_reservation") {
        setMessage("Reservation cancellation completed. The refund amount is shown in the result.");
      } else if (pending.tool === "issue_refund") {
        setMessage("Sandbox refund action completed. No real payment was moved.");
      } else {
        setMessage(resumed.answer || "Approved action resumed.");
      }
      setPending(null);
      setApprovals([]);
      setTab("trips");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Approval could not be completed.");
    } finally {
      setBusy("");
    }
  }

  async function rejectPending(approval: Approval) {
    if (!pending || approval.id !== pending.approvalId) {
      setError("This approval is not attached to the pending demo action in this browser session.");
      return;
    }
    setBusy("reject");
    setError("");
    try {
      await requestJson("/api/backend/v1/approvals/" + approval.id + "/reject", {
        method: "POST",
        body: JSON.stringify({ rationale: "Rejected in the TripSphere synthetic demo." })
      });
      await switchToProposer(pending.proposer);
      await requestJson("/api/backend/v1/agent/runs/" + pending.runId + "/resume", { method: "POST" });
      setPending(null);
      setApprovals([]);
      setMessage("Action rejected. No reservation change was made.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Rejection failed.");
    } finally {
      setBusy("");
    }
  }

  async function lookupReservation() {
    if (!authenticated) return;
    setBusy("reservation");
    setError("");
    setMessage("");
    try {
      const run = await runAgent("Show reservation " + reservationId.trim());
      const result = getToolResult(run, "get_reservation");
      if (!result) throw new Error(run.answer || "Reservation was not found or is not visible to this demo user.");
      setReservation(result);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Reservation lookup failed.");
      setReservation(null);
    } finally {
      setBusy("");
    }
  }

  async function askAssistant() {
    if (!authenticated) return;
    setBusy("assistant");
    setError("");
    setMessage("");
    try {
      const result = await requestJson<Record<string, unknown>>("/api/backend/v1/ask", {
        method: "POST",
        body: JSON.stringify({ question })
      });
      setAnswer(result);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Travel assistant is unavailable.");
      setAnswer(null);
    } finally {
      setBusy("");
    }
  }

  async function logout() {
    await requestJson("/api/session", { method: "DELETE" });
    setAuthenticated(false);
    setIdentity({ tenant: "acme", userId: "traveler-demo", role: "traveler" });
    setProperties([]);
    setApprovals([]);
    setReservation(null);
    setPending(null);
    setLatestHold("");
    setMessage("Demo session ended.");
  }

  useEffect(() => {
    if (tab === "approvals" && authenticated && roleCanApprove) {
      loadApprovals();
    }
    // The active persona determines whether the approvals endpoint is permitted.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, authenticated, identity.role]);

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">✦</div>
          <div>
            <div className="brand-name">TripSphere</div>
            <div className="brand-sub">Stay curious. Go further.</div>
          </div>
        </div>

        <nav className="nav-list" aria-label="Main navigation">
          {NAV.map((item) => (
            <button
              key={item.id}
              className={"nav-button" + (tab === item.id ? " active" : "")}
              onClick={() => setTab(item.id)}
            >
              <span className="nav-icon">{item.icon}</span>{item.label}
            </button>
          ))}
        </nav>

        <div className="sidebar-note">
          <strong>Built on one shared engine</strong>
          TripSphere reuses app_shell identity scopes, agent orchestration, approval gates and audit controls.
        </div>
      </aside>

      <main className="main">
        <header className="topbar">
          <div>
            <div className="eyebrow">Travel, thoughtfully planned</div>
            <h1 className="top-title">Your next chapter starts here.</h1>
            <p className="top-description">Discover considered stays, check real-time-in-demo availability and keep every booking decision visible.</p>
          </div>
          <div className="top-actions">
            <span className="sandbox-pill">Synthetic sandbox</span>
            {authenticated && (
              <>
                <span className="identity-pill">{roleNote} · {identity.tenant}</span>
                <button className="quiet-button button-small" onClick={logout}>Sign out</button>
              </>
            )}
          </div>
        </header>

        <div className="content">
          {!authenticated ? (
            <section className="panel">
              <div className="eyebrow">Welcome to TripSphere</div>
              <h2 className="section-title" style={{ fontSize: 26, marginTop: 8 }}>Enter the travel demo</h2>
              <p className="section-subtitle">Choose a synthetic persona to explore the traveler and staff workflows. This is a demo identity selector, not a production login system.</p>
              <div className="identity-grid" style={{ marginTop: 22 }}>
                <div className="field">
                  <label htmlFor="tenant">Synthetic tenant</label>
                  <select id="tenant" value={identity.tenant} onChange={(e) => setIdentity({ ...identity, tenant: e.target.value as Identity["tenant"] })}>
                    <option value="acme">ACME Travel Demo</option>
                    <option value="globex">Globex Travel Demo</option>
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="userId">Demo user ID</label>
                  <input id="userId" value={identity.userId} onChange={(e) => setIdentity({ ...identity, userId: e.target.value })} />
                </div>
                <div className="field">
                  <label htmlFor="role">Persona</label>
                  <select id="role" value={identity.role} onChange={(e) => setIdentity({ ...identity, role: e.target.value as Role })}>
                    {Object.entries(ROLE_LABELS).map(([value, label]) => <option value={value} key={value}>{label}</option>)}
                  </select>
                </div>
              </div>
              <div className="button-row" style={{ marginTop: 18 }}>
                <button className="primary-button" onClick={() => setSession(identity)}>Enter TripSphere <span aria-hidden>→</span></button>
                <span className="helper-text">The seeded reservation belongs to user ID traveler-demo.</span>
              </div>
            </section>
          ) : (
            <>
              {tab === "discover" && (
                <div className="tab-content">
                  <section className="hero">
                    <div>
                      <div className="hero-kicker">A little space to get away</div>
                      <h2>Find a stay that feels like yours.</h2>
                      <p>From a quiet lakeside morning to a heritage-city weekend, explore synthetic stays in a simple, approval-aware booking flow.</p>
                    </div>
                    <div className="hero-side">
                      <div className="hero-art">
                        <span className="art-stamp">THE TRIPSPHERE EDIT</span>
                        <span className="art-caption">Take the scenic route.</span>
                      </div>
                    </div>
                  </section>

                  <div className="stats">
                    <div className="stat-card"><div className="stat-value">03</div><div className="stat-label">Sample properties</div></div>
                    <div className="stat-card"><div className="stat-value">08</div><div className="stat-label">Demo personas</div></div>
                    <div className="stat-card"><div className="stat-value">15 min</div><div className="stat-label">Inventory hold window</div></div>
                  </div>

                  <div className="section-head">
                    <div><h2 className="section-title">Where would you like to go?</h2><p className="section-subtitle">Search the sample properties and room inventory in app_shell.</p></div>
                  </div>
                  <section className="panel">
                    <div className="search-grid">
                      <div className="field">
                        <label htmlFor="city">Destination</label>
                        <select id="city" value={city} onChange={(e) => setCity(e.target.value)}>
                          {["Bhopal", "Indore", "Ujjain", "Jaipur", "Pune", "Mumbai", "Delhi", "Hyderabad"].map((v) => <option key={v}>{v}</option>)}
                        </select>
                      </div>
                      <div className="field">
                        <label htmlFor="guests">Guests</label>
                        <select id="guests" value={guests} onChange={(e) => setGuests(Number(e.target.value))}>
                          {[1, 2, 3, 4, 5].map((v) => <option value={v} key={v}>{v} guests</option>)}
                        </select>
                      </div>
                      <div className="field">
                        <label htmlFor="checkIn">Check in</label>
                        <input id="checkIn" type="date" value={checkIn} min="2026-12-15" onChange={(e) => setCheckIn(e.target.value)} />
                      </div>
                      <div className="field">
                        <label htmlFor="checkOut">Check out</label>
                        <input id="checkOut" type="date" value={checkOut} min={checkIn} onChange={(e) => setCheckOut(e.target.value)} />
                      </div>
                      <button className="primary-button" disabled={busy === "search" || checkOut <= checkIn} onClick={searchProperties}>
                        {busy === "search" ? "Searching…" : "Search stays"}
                      </button>
                    </div>
                  </section>

                  <div className="section-head">
                    <div><h2 className="section-title">Places with a point of view</h2><p className="section-subtitle">All properties and inventory are synthetic demo records.</p></div>
                    {properties.length > 0 && <span className="status">{properties.length} results</span>}
                  </div>
                  {busy === "search" ? <div className="loader">Finding available properties…</div> : null}
                  {properties.length > 0 ? (
                    <div className="properties">
                      {properties.map((property, index) => (
                        <article className="property-card" key={property.property_id}>
                          <div className={"property-art " + (index === 1 ? "heritage" : index === 2 ? "city" : "")}>
                            <span>{property.city} · Demo property</span>
                          </div>
                          <div className="property-body">
                            <div className="property-title-row">
                              <h3 className="property-name">{property.name}</h3>
                              <span className="rating">★ {property.rating.toFixed(1)}</span>
                            </div>
                            <div className="property-meta">{property.address}</div>
                            <div className="room-list">
                              {property.room_types.map((room) => (
                                <div key={room.room_type_id} className="room-row">
                                  <div>
                                    <div className="room-name">{room.name}</div>
                                    <div className="room-capacity">Up to {room.max_guests} guests · {room.room_type_id}</div>
                                  </div>
                                  <div>
                                    <div className="room-rate">{currency(room.rate_paise)}<small>per night</small></div>
                                    <button className="secondary-button button-small" style={{ marginTop: 8 }} disabled={busy === "availability-" + room.room_type_id} onClick={() => checkAvailability(property, room)}>
                                      {busy === "availability-" + room.room_type_id ? "Checking…" : "Check dates"}
                                    </button>
                                    <button className="primary-button button-small" style={{ marginTop: 6 }} disabled={busy === "action" || identity.role !== "traveler"} onClick={() => startWrite(
                                      "Hold room " + room.room_type_id + " at " + property.property_id + " from " + checkIn + " to " + checkOut + " for " + guests + " guests",
                                      "create_inventory_hold",
                                      "property_manager"
                                    )}>Request hold</button>
                                  </div>
                                </div>
                              ))}
                            </div>
                          </div>
                        </article>
                      ))}
                    </div>
                  ) : (
                    <div className="empty">Search a destination to see the synthetic property catalogue.</div>
                  )}
                  {identity.role !== "traveler" && <div className="notice">Room holds are submitted by a traveler persona. Switch to Traveler to start a booking request.</div>}
                </div>
              )}

              {tab === "trips" && (
                <div className="tab-content">
                  <div className="section-head">
                    <div><h2 className="section-title">Your trips</h2><p className="section-subtitle">Look up your reservation and continue the booking lifecycle.</p></div>
                    <span className="status">Sandbox data</span>
                  </div>
                  <div className="two-col">
                    <section className="panel">
                      <h3 className="section-title">Reservation lookup</h3>
                      <p className="section-subtitle">The seeded sample reservation is owned by traveler-demo in the ACME tenant.</p>
                      <div className="field" style={{ marginTop: 17 }}>
                        <label htmlFor="reservationId">Reservation reference</label>
                        <input id="reservationId" value={reservationId} onChange={(e) => setReservationId(e.target.value)} placeholder="RSV-DEMO-1001" />
                      </div>
                      <button className="primary-button" style={{ marginTop: 13 }} disabled={busy === "reservation"} onClick={lookupReservation}>
                        {busy === "reservation" ? "Looking up…" : "Find reservation"}
                      </button>
                      {reservation && (
                        <div style={{ marginTop: 18 }}>
                          <div className="list-row"><div className="list-main"><strong>{String(reservation.reservation_id)}</strong><span>Reservation reference</span></div><span className="status">{String(reservation.status)}</span></div>
                          <div className="list-row"><div className="list-main"><strong>{dateLabel(String(reservation.check_in))} – {dateLabel(String(reservation.check_out))}</strong><span>Stay dates</span></div><span className="status">{String(reservation.payment_status)}</span></div>
                        </div>
                      )}
                    </section>
                    <section className="panel">
                      <h3 className="section-title">Your latest inventory hold</h3>
                      {latestHold ? (
                        <>
                          <div className="success-note" style={{ marginTop: 14 }}>Hold <strong>{latestHold}</strong> is ready for the next step.</div>
                          <div className="helper-text" style={{ marginTop: 10 }}>The hold is active for 15 minutes and will expire if it is not confirmed.</div>
                          <button className="primary-button" style={{ marginTop: 14 }} disabled={busy === "action" || identity.role !== "traveler"} onClick={() => startWrite("Confirm hold " + latestHold + " with sandbox payment succeeded", "confirm_reservation", "property_manager")}>Confirm with sandbox payment</button>
                          <button className="quiet-button" style={{ marginTop: 8 }} disabled={busy === "action" || identity.role !== "traveler"} onClick={() => startWrite("Confirm hold " + latestHold + " with sandbox payment failed", "confirm_reservation", "property_manager")}>Simulate payment failure</button>
                        </>
                      ) : <div className="empty" style={{ marginTop: 16 }}>No hold from this session yet. Find a stay and request an inventory hold.</div>}
                    </section>
                  </div>
                  <section className="panel">
                    <h3 className="section-title">Reservation actions</h3>
                    <p className="section-subtitle">The selected reservation is only modified after a separate approver accepts the request.</p>
                    <div className="field" style={{ maxWidth: 420, marginTop: 15 }}>
                      <label htmlFor="actionReservation">Reservation reference</label>
                      <input id="actionReservation" value={reservationId} onChange={(e) => setReservationId(e.target.value)} />
                    </div>
                    <div className="button-row" style={{ marginTop: 13 }}>
                      <button className="danger-button" disabled={busy === "action" || identity.role !== "traveler"} onClick={() => startWrite("Cancel reservation " + reservationId, "cancel_reservation", "property_manager")}>Request cancellation</button>
                      <button className="secondary-button" disabled={busy === "action" || identity.role !== "booking_support_agent"} onClick={() => startWrite("Issue refund for reservation " + reservationId + " in sandbox", "issue_refund", "finance_agent")}>Issue sandbox refund</button>
                    </div>
                    <p className="helper-text" style={{ marginTop: 12 }}>Refunds are simulated. This demo does not connect to a card network or move money.</p>
                  </section>
                </div>
              )}

              {tab === "approvals" && (
                <div className="tab-content">
                  <div className="section-head">
                    <div><h2 className="section-title">Booking approvals</h2><p className="section-subtitle">A different human persona must approve every write request.</p></div>
                    <button className="quiet-button button-small" disabled={busy === "approvals" || !roleCanApprove} onClick={loadApprovals}>Refresh</button>
                  </div>
                  {!roleCanApprove ? (
                    <section className="panel">
                      <div className="notice">Your current persona cannot approve booking actions. Change the persona to Property manager for holds, confirmations and cancellations, or Finance agent for sandbox refunds.</div>
                      <div className="button-row" style={{ marginTop: 14 }}>
                        <button className="secondary-button" onClick={() => setSession({ tenant: identity.tenant, userId: "property-manager-demo", role: "property_manager" })}>Switch to Property manager</button>
                        <button className="quiet-button" onClick={() => setSession({ tenant: identity.tenant, userId: "finance-agent-demo", role: "finance_agent" })}>Switch to Finance agent</button>
                      </div>
                    </section>
                  ) : (
                    <>
                      {pending && <div className="notice">Waiting for approval <strong>{pending.approvalId}</strong> for {pending.tool}. Approval runs under a separate identity; after approval the original traveler run resumes.</div>}
                      {busy === "approvals" ? <div className="loader">Loading pending approvals…</div> : null}
                      {approvals.length ? (
                        approvals.map((approval) => (
                          <article className="approval-card" key={approval.id}>
                            <div className="property-title-row">
                              <div><div className="eyebrow">Human approval required</div><h3 className="property-name" style={{ marginTop: 5 }}>{approval.tool.replaceAll("_", " ")}</h3></div>
                              <span className="status waiting">Pending</span>
                            </div>
                            <div className="approval-args">{JSON.stringify(approval.args, null, 2)}</div>
                            <div className="helper-text">Proposed by {approval.proposed_by} · {new Date(approval.proposed_at).toLocaleString("en-IN")}</div>
                            {pending?.approvalId === approval.id ? (
                              <div className="button-row">
                                <button className="primary-button" disabled={busy === "approve"} onClick={() => approvePending(approval)}>{busy === "approve" ? "Approving…" : "Approve and resume"}</button>
                                <button className="danger-button" disabled={busy === "reject"} onClick={() => rejectPending(approval)}>Reject</button>
                              </div>
                            ) : <div className="helper-text">This approval belongs to a different browser run. Only the action created in this session can be resumed here.</div>}
                          </article>
                        ))
                      ) : busy !== "approvals" && !pending ? (
                        <div className="empty">No pending approvals are visible for this tenant.</div>
                      ) : null}
                    </>
                  )}
                </div>
              )}

              {tab === "assistant" && (
                <div className="tab-content">
                  <div className="section-head">
                    <div><h2 className="section-title">A little local insight</h2><p className="section-subtitle">Ask about synthetic property policies and retrieve the source notes behind the answer.</p></div>
                    <span className="status">Grounded demo</span>
                  </div>
                  <section className="panel">
                    <div className="field">
                      <label htmlFor="question">Ask TripSphere</label>
                      <textarea id="question" rows={3} value={question} onChange={(e) => setQuestion(e.target.value)} style={{ resize: "vertical" }} />
                    </div>
                    <button className="primary-button" style={{ marginTop: 13 }} disabled={busy === "assistant" || !question.trim()} onClick={askAssistant}>
                      {busy === "assistant" ? "Thinking…" : "Ask travel assistant"}
                    </button>
                    {answer && (
                      <div style={{ marginTop: 20 }}>
                        <div className="success-note">{String(answer.answer || "")}</div>
                        {Array.isArray(answer.verified_facts) && answer.verified_facts.length > 0 && (
                          <div style={{ marginTop: 13 }}><div className="eyebrow">Verified facts</div><ul>{(answer.verified_facts as string[]).map((fact) => <li key={fact}>{fact}</li>)}</ul></div>
                        )}
                        {Array.isArray(answer.citations) && answer.citations.length > 0 && (
                          <div style={{ marginTop: 13 }}><div className="eyebrow">Source notes</div>
                            {(answer.citations as Array<Record<string, unknown>>).map((citation, index) => (
                              <div className="activity" key={String(citation.source_ref || index)}><div className="activity-dot" /><div><strong>{String(citation.title || "Travel policy")}</strong><p>{String(citation.snippet || citation.source_ref || "")}</p></div></div>
                            ))}
                          </div>
                        )}
                        <p className="helper-text">{String(answer.label || "Generated answer")} · Confidence is a heuristic, not a probability of correctness.</p>
                      </div>
                    )}
                  </section>
                </div>
              )}
            </>
          )}

          {error && <div style={{ marginTop: 16 }}><ErrorNote>{error}</ErrorNote></div>}
          {message && <div style={{ marginTop: 16 }}><SuccessNote>{message}</SuccessNote></div>}
        </div>

        <footer className="footer">
          <span>TripSphere · App 04 in the nine-app shell</span>
          <span>All properties, users, inventory and payments in this preview are synthetic.</span>
        </footer>
      </main>
    </div>
  );
}
