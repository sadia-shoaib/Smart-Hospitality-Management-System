const API_PREFIX = "/api/v1";
const ROLE_KEY = "hospitality.role";
const PROFILE_KEY = "hospitality.guest";
const PORTALS = {
  guest: { label: "Guest", home: "/guest.html" },
  receptionist: { label: "Front desk", home: "/dashboard.html" },
  housekeeping: { label: "Housekeeping", home: "/housekeeping.html" },
  admin: { label: "Admin", home: "/admin.html" },
};

class ApiError extends Error {
  constructor(message, status, payload) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.payload = payload;
  }
}

function getRole() {
  return localStorage.getItem(ROLE_KEY) || "";
}

function setRole(role) {
  localStorage.setItem(ROLE_KEY, role);
  setRoleChip();
}

function ensureRole(role) {
  if (getRole() !== role) {
    setRole(role);
    toast(`Acting as ${PORTALS[role]?.label || role} for this portal`, "info");
  }
}

function getGuestProfile() {
  try {
    return JSON.parse(localStorage.getItem(PROFILE_KEY) || "null");
  } catch {
    return null;
  }
}

function setGuestProfile(profile) {
  localStorage.setItem(PROFILE_KEY, JSON.stringify(profile));
}

function setRoleChip() {
  const chip = document.getElementById("role-chip");
  if (!chip) return;
  const role = getRole();
  chip.textContent = role ? (PORTALS[role]?.label || role) : "no role";
}

async function api(path, options = {}) {
  const { method = "GET", body, role } = options;
  const headers = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const headerRole = role !== undefined ? role : getRole();
  if (headerRole) headers["X-User-Role"] = headerRole;

  let response;
  try {
    response = await fetch(API_PREFIX + path, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError("Cannot reach the API server. Is uvicorn running?", 0, null);
  }

  let payload = null;
  const text = await response.text();
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = text;
    }
  }

  if (!response.ok) {
    const raw = payload?.error?.message ?? payload?.detail ?? `Request failed (HTTP ${response.status})`;
    const message = typeof raw === "string" ? raw : JSON.stringify(raw);
    throw new ApiError(message, response.status, payload);
  }
  return payload;
}

function toast(message, kind = "info") {
  let host = document.getElementById("toasts");
  if (!host) {
    host = document.createElement("div");
    host.id = "toasts";
    document.body.appendChild(host);
  }
  const node = document.createElement("div");
  node.className = "toast" + (kind === "error" ? " toast-error" : kind === "success" ? " toast-success" : "");
  node.setAttribute("role", "status");
  node.textContent = message;
  host.appendChild(node);
  setTimeout(() => node.remove(), 4200);
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  }[ch]));
}

function money(value) {
  return "Rs " + Number(value || 0).toLocaleString("en-PK", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function isoDate(offsetDays = 0) {
  const d = new Date();
  d.setDate(d.getDate() + offsetDays);
  const mm = String(d.getMonth() + 1).padStart(2, "0");
  const dd = String(d.getDate()).padStart(2, "0");
  return `${d.getFullYear()}-${mm}-${dd}`;
}

function badge(text) {
  const raw = String(text ?? "");
  return `<span class="badge badge-${escapeHtml(raw)}">${escapeHtml(raw.replaceAll("_", " "))}</span>`;
}

function formatTime(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString();
}

function qs(id) {
  return document.getElementById(id);
}

function renderAddOnChecks(host, catalog, selected = []) {
  host.innerHTML = Object.entries(catalog.add_ons).map(([name, info]) => `
    <label class="check">
      <input type="checkbox" name="addon" value="${escapeHtml(name)}" ${selected.includes(name) ? "checked" : ""}>
      <span>
        <strong>${escapeHtml(name.replaceAll("_", " "))}</strong> — ${money(info.price)} ${info.pricing === "per_night" ? "/night" : "once"}
        <br><span class="muted small">${escapeHtml(info.description)}</span>
      </span>
    </label>`).join("");
}

function renderBookingSummary(booking) {
  const p = booking.pricing;
  const addOns = booking.add_ons.length ? booking.add_ons.join(", ") : "none";
  return `
    <div class="row between">
      <h2>Booking #${booking.id}</h2>
      <div class="row">${badge(booking.state)} ${badge(booking.payment.status)}</div>
    </div>
    <dl class="kv">
      <div><dt>Guest</dt><dd>${escapeHtml(booking.guest.name)}</dd></div>
      <div><dt>Contact</dt><dd>${escapeHtml(booking.guest.email)}<br>${escapeHtml(booking.guest.phone)}</dd></div>
      <div><dt>Room</dt><dd>${escapeHtml(booking.room.number)} · ${escapeHtml(booking.room.room_type)}</dd></div>
      <div><dt>Dates</dt><dd>${escapeHtml(booking.check_in)} → ${escapeHtml(booking.check_out)} (${p.nights} night${p.nights === 1 ? "" : "s"})</dd></div>
      <div><dt>Adults</dt><dd>${booking.adults}</dd></div>
      <div><dt>Add-ons</dt><dd>${escapeHtml(addOns)}</dd></div>
      <div><dt>Pricing rule</dt><dd>${escapeHtml(p.rule)}</dd></div>
      <div><dt>Room total</dt><dd>${money(p.room_total)}</dd></div>
      <div><dt>Add-ons total</dt><dd>${money(p.add_ons_total)}</dd></div>
      <div><dt>Surcharge</dt><dd>${money(p.surcharge)}</dd></div>
      <div><dt>Tax</dt><dd>${money(p.tax)}</dd></div>
      <div><dt>Total</dt><dd>${money(p.total)}</dd></div>
      <div><dt>Payment</dt><dd>${booking.payment.method ? escapeHtml(booking.payment.method) : "—"} (${escapeHtml(booking.payment.status)})</dd></div>
      <div><dt>Reference</dt><dd>${booking.payment.reference ? escapeHtml(booking.payment.reference) : "—"}</dd></div>
      <div><dt>Room ready</dt><dd>${booking.room_ready ? "yes" : "no"}</dd></div>
      <div><dt>Special requests</dt><dd>${booking.special_requests ? escapeHtml(booking.special_requests) : "—"}</dd></div>
    </dl>`;
}

function renderNotifications(host, notifications) {
  if (!notifications.length) {
    host.innerHTML = `<p class="empty">No notifications for this booking yet.</p>`;
    return;
  }
  host.innerHTML = `<div class="list">` + notifications.map((n) => `
    <div class="list-item">
      <div class="row between">
        <div class="row">${badge(n.channel)} ${badge(n.event)}</div>
        <span class="muted small">${escapeHtml(formatTime(n.created_at))}</span>
      </div>
      <div>${escapeHtml(n.message)}</div>
      <div class="muted small">to ${escapeHtml(n.recipient)}</div>
    </div>`).join("") + `</div>`;
}
