let catalog = null;
let activeBooking = null;

function renderProfile() {
  const p = getGuestProfile();
  if (!p) {
    qs("profile-card").innerHTML = `
      <h2>Guest account</h2>
      <p class="muted">Sign in to your guest account or create one to pre-fill your details and manage bookings.</p>
      <div class="row" style="margin-top:10px;">
        <a class="btn btn-primary" href="/guest-login.html">Sign in</a>
        <a class="btn" href="/register.html">Create account</a>
      </div>`;
    return;
  }
  qs("profile-card").innerHTML = `
    <h2>${p.account ? "Signed-in guest" : "Guest profile"}</h2>
    <dl class="kv">
      <div><dt>Name</dt><dd>${escapeHtml(p.name)}</dd></div>
      <div><dt>Email</dt><dd>${escapeHtml(p.email)}</dd></div>
      <div><dt>Phone</dt><dd>${escapeHtml(p.phone)}</dd></div>
    </dl>
    <div class="row" style="margin-top:10px;">
      ${p.account
        ? '<button class="btn btn-sm" type="button" data-guest-signout>Sign out</button>'
        : '<a class="btn btn-sm" href="/register.html">Create account</a><a class="btn btn-sm" href="/guest-login.html">Sign in</a>'}
    </div>`;
}

function prefillGuest() {
  const p = getGuestProfile();
  if (!p) return;
  qs("g-name").value = p.name || "";
  qs("g-email").value = p.email || "";
  qs("g-phone").value = p.phone || "";
}

async function loadCatalog() {
  catalog = await api("/catalog");
  qs("room-type").innerHTML = Object.entries(catalog.room_rates)
    .map(([type, rate]) => `<option value="${type}">${type} — ${money(rate)}/night</option>`)
    .join("");
  renderAddOnChecks(qs("add-ons"), catalog);
  qs("package").innerHTML = `<option value="">No package</option>` +
    Object.entries(catalog.packages)
      .map(([name, items]) => `<option value="${name}">${name} (${items.join(", ")})</option>`)
      .join("");
  qs("check-in").value = isoDate(1);
  qs("check-out").value = isoDate(3);
}

async function checkAvailability() {
  const host = qs("availability-result");
  const roomType = qs("room-type").value;
  const checkIn = qs("check-in").value;
  const checkOut = qs("check-out").value;
  host.classList.remove("hidden");
  try {
    const data = await api(`/rooms/availability?room_type=${encodeURIComponent(roomType)}&check_in=${checkIn}&check_out=${checkOut}`);
    if (data.available_count > 0) {
      host.className = "alert alert-success";
      host.textContent = `${data.available_count} ${roomType} room(s) free: ${data.rooms.map((r) => r.number).join(", ")}`;
    } else {
      host.className = "alert alert-danger";
      host.textContent = `No ${roomType} rooms free for ${checkIn} → ${checkOut}.`;
    }
  } catch (err) {
    host.className = "alert alert-danger";
    host.textContent = err.message;
  }
}

async function createBooking(event) {
  event.preventDefault();
  const addOns = [...document.querySelectorAll('input[name="addon"]:checked')].map((i) => i.value);
  const guest = {
    name: qs("g-name").value.trim(),
    email: qs("g-email").value.trim().toLowerCase(),
    phone: qs("g-phone").value.trim(),
  };
  const payload = {
    guest,
    room_type: qs("room-type").value,
    check_in: qs("check-in").value,
    check_out: qs("check-out").value,
    adults: Number(qs("adults").value),
    add_ons: addOns,
    special_requests: qs("special-requests").value.trim() || null,
  };
  const pkg = qs("package").value;
  if (pkg) payload.package = pkg;

  try {
    const result = await api("/bookings", { method: "POST", body: payload });
    setGuestProfile(guest);
    renderProfile();
    toast(`${result.message} (#${result.booking.id})`, "success");
    qs("booking-id").value = result.booking.id;
    qs("pay-panel").classList.add("hidden");
    await loadBooking(result.booking.id);
  } catch (err) {
    toast(err.message, "error");
  }
}

function renderBooking(booking) {
  const actions = [];
  if (booking.allowed_actions.includes("pay")) {
    actions.push(`<button class="btn btn-primary" data-action="pay" type="button">Pay now</button>`);
  }
  if (booking.allowed_actions.includes("cancel")) {
    actions.push(`<button class="btn btn-danger" data-action="cancel" type="button">Cancel booking</button>`);
  }
  const staffNote = booking.allowed_actions.some((a) => ["room_ready", "check_in", "check_out"].includes(a))
    ? `<p class="muted small">Front desk handles the next steps${booking.allowed_actions.includes("room_ready") ? " (mark room ready)" : ""}${booking.allowed_actions.includes("check_in") ? " (check in)" : ""}${booking.allowed_actions.includes("check_out") ? " (check out)" : ""}.</p>`
    : `<p class="muted small">This booking is ${booking.state.replaceAll("_", " ").toLowerCase()}.</p>`;

  qs("booking-result").innerHTML = renderBookingSummary(booking) +
    (actions.length ? `<div class="row" id="booking-actions">${actions.join("")}</div>` : "") +
    staffNote;
}

async function loadBooking(id) {
  try {
    activeBooking = await api(`/bookings/${id}`);
    renderBooking(activeBooking);
    await loadNotifications(id);
  } catch (err) {
    activeBooking = null;
    qs("booking-result").innerHTML = `<p class="empty">Booking not found: ${escapeHtml(err.message)}</p>`;
    qs("notifications").innerHTML = `<p class="empty">No notifications to show.</p>`;
    qs("pay-panel").classList.add("hidden");
    toast(err.message, "error");
  }
}

async function loadNotifications(id) {
  try {
    const notifications = await api(`/bookings/${id}/notifications`);
    renderNotifications(qs("notifications"), notifications);
  } catch (err) {
    toast(err.message, "error");
  }
}

async function runAction(action) {
  if (!activeBooking) return;
  if (action === "pay") {
    qs("pay-booking-id").textContent = `#${activeBooking.id}`;
    qs("pay-panel").classList.remove("hidden");
    qs("pay-panel").scrollIntoView({ behavior: "smooth", block: "center" });
    return;
  }
  if (action === "cancel") {
    if (!confirm(`Cancel booking #${activeBooking.id}?`)) return;
  }
  try {
    const result = await api(`/bookings/${activeBooking.id}/${action}`, { method: "POST" });
    toast(`${result.message} · events: ${result.events_published.join(", ") || "none"}`, "success");
    await loadBooking(activeBooking.id);
  } catch (err) {
    toast(err.message, "error");
  }
}

function syncPaymentFields() {
  const method = qs("pay-method").value;
  qs("card-fields").classList.toggle("hidden", method !== "card");
  qs("online-fields").classList.toggle("hidden", method !== "online");
}

async function submitPayment(event) {
  event.preventDefault();
  if (!activeBooking) return;
  const method = qs("pay-method").value;
  const body = { method };
  if (method === "card") {
    Object.assign(body, {
      card_number: qs("card-number").value.trim(),
      card_holder: qs("card-holder").value.trim(),
      expiry: qs("card-expiry").value.trim(),
      cvv: qs("card-cvv").value.trim(),
    });
  }
  if (method === "online") {
    Object.assign(body, {
      provider: qs("online-provider").value,
      token: qs("online-token").value.trim(),
    });
  }
  try {
    const result = await api(`/bookings/${activeBooking.id}/payments`, { method: "POST", body });
    toast(`${result.message} · events: ${result.events_published.join(", ") || "none"}`, "success");
    qs("pay-panel").classList.add("hidden");
    await loadBooking(activeBooking.id);
  } catch (err) {
    toast(err.message, "error");
  }
}

async function initGuest() {
  ensureRole("guest");
  renderProfile();
  try {
    await loadCatalog();
    prefillGuest();
  } catch (err) {
    toast(err.message, "error");
  }
  qs("check-availability").addEventListener("click", checkAvailability);
  qs("booking-form").addEventListener("submit", createBooking);
  qs("load-booking").addEventListener("click", () => {
    const id = Number(qs("booking-id").value);
    if (!id) { toast("Enter a booking number", "error"); return; }
    loadBooking(id);
  });
  qs("booking-result").addEventListener("click", (event) => {
    const btn = event.target.closest("[data-action]");
    if (btn) runAction(btn.dataset.action);
  });
  qs("pay-method").addEventListener("change", syncPaymentFields);
  qs("pay-form").addEventListener("submit", submitPayment);
  qs("pay-close").addEventListener("click", () => qs("pay-panel").classList.add("hidden"));
  qs("profile-card").addEventListener("click", (event) => {
    if (!event.target.closest("[data-guest-signout]")) return;
    localStorage.removeItem(PROFILE_KEY);
    toast("Signed out of guest account", "info");
    renderProfile();
  });
  syncPaymentFields();
}

initGuest();
