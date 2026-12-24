let staffCache = [];

async function loadAnalytics() {
  const host = qs("analytics-grid");
  try {
    const a = await api("/analytics");
    const cards = [
      ["Rooms", a.room_count],
      ["Occupied", a.occupied_count],
      ["Occupancy rate", `${(a.occupancy_rate * 100).toFixed(1)}%`],
      ["Paid revenue", money(a.revenue)],
      ["Bookings", a.booking_count],
      ["Top room type", a.most_booked_room_type ? `${a.most_booked_room_type} (${a.most_booked_room_count})` : "—"],
    ];
    host.innerHTML = cards.map(([label, value]) => `
      <div class="card" style="background:var(--surface-2);">
        <div class="stat-label">${escapeHtml(label)}</div>
        <div class="stat">${escapeHtml(String(value))}</div>
      </div>`).join("");
  } catch (err) {
    host.innerHTML = `<p class="empty">${escapeHtml(err.message)}</p>`;
    toast(err.message, "error");
  }
}

async function loadPricing() {
  const host = qs("pricing-rows");
  try {
    const rules = await api("/pricing-rules");
    host.innerHTML = rules.map((r) => `
      <tr>
        <td><strong>${escapeHtml(r.rule)}</strong></td>
        <td><input type="number" min="0" max="100" step="0.1" value="${(r.surcharge_rate * 100).toFixed(1)}" data-surcharge="${escapeHtml(r.rule)}" style="width:90px;"></td>
        <td><input type="number" min="0" max="100" step="0.1" value="${(r.tax_rate * 100).toFixed(1)}" data-tax="${escapeHtml(r.rule)}" style="width:90px;"></td>
        <td><button class="btn btn-sm btn-primary" type="button" data-save-rule="${escapeHtml(r.rule)}">Save</button></td>
      </tr>`).join("");
  } catch (err) {
    host.innerHTML = `<tr><td colspan="4" class="empty">${escapeHtml(err.message)}</td></tr>`;
    toast(err.message, "error");
  }
}

async function savePricingRule(rule) {
  const surcharge = Number(document.querySelector(`[data-surcharge="${rule}"]`).value);
  const tax = Number(document.querySelector(`[data-tax="${rule}"]`).value);
  try {
    const updated = await api(`/pricing-rules/${rule}`, {
      method: "PATCH",
      body: { surcharge_rate: surcharge / 100, tax_rate: tax / 100 },
    });
    toast(`Rule "${updated.rule}" saved: surcharge ${(updated.surcharge_rate * 100).toFixed(1)}%, tax ${(updated.tax_rate * 100).toFixed(1)}%`, "success");
    await loadPricing();
  } catch (err) {
    toast(err.message, "error");
  }
}

async function loadStaff() {
  const host = qs("admin-staff-rows");
  try {
    staffCache = await api("/staff");
    if (!staffCache.length) {
      host.innerHTML = `<tr><td colspan="6" class="empty">No staff yet.</td></tr>`;
      return;
    }
    host.innerHTML = staffCache.map((s) => `
      <tr>
        <td>${s.id}</td>
        <td>${escapeHtml(s.name)}</td>
        <td>${escapeHtml(s.email)}</td>
        <td>
          <select data-staff-role="${s.id}">
            ${["receptionist", "housekeeping", "admin"].map((role) => `<option value="${role}" ${role === s.role ? "selected" : ""}>${role}</option>`).join("")}
          </select>
        </td>
        <td>${s.active ? '<span class="badge badge-AVAILABLE">active</span>' : '<span class="badge badge-CANCELLED">inactive</span>'}</td>
        <td>
          <div class="row">
            <button class="btn btn-sm btn-primary" type="button" data-save-staff="${s.id}">Save role</button>
            <button class="btn btn-sm" type="button" data-toggle-staff="${s.id}">${s.active ? "Deactivate" : "Activate"}</button>
            <button class="btn btn-sm btn-danger" type="button" data-delete-staff="${s.id}">Delete</button>
          </div>
        </td>
      </tr>`).join("");
  } catch (err) {
    host.innerHTML = `<tr><td colspan="6" class="empty">${escapeHtml(err.message)}</td></tr>`;
    toast(err.message, "error");
  }
}

function housekeepingOptions(selectedId) {
  const keepers = staffCache.filter((s) => s.role === "housekeeping");
  return `<option value="">Unassigned</option>` + keepers.map((s) =>
    `<option value="${s.id}" ${s.id === selectedId ? "selected" : ""}>${escapeHtml(s.name)}</option>`).join("");
}

async function loadRooms() {
  const host = qs("admin-room-rows");
  try {
    const rooms = await api("/rooms");
    host.innerHTML = rooms.map((r) => `
      <tr>
        <td><strong>${escapeHtml(r.number)}</strong></td>
        <td>${escapeHtml(r.room_type)}</td>
        <td><input type="number" min="1" step="0.01" value="${r.price_per_night}" data-room-price="${r.id}" style="width:95px;"></td>
        <td>${badge(r.status)}</td>
        <td class="muted small">${escapeHtml(r.amenities.join(", ")) || "—"}</td>
        <td>
          <div class="row">
            <select data-room-staff="${r.id}">${housekeepingOptions(r.assigned_staff_id)}</select>
            <button class="btn btn-sm" type="button" data-assign-room="${r.id}">Assign</button>
          </div>
        </td>
        <td>
          <div class="row">
            <button class="btn btn-sm btn-primary" type="button" data-save-room="${r.id}">Save price</button>
            <button class="btn btn-sm btn-danger" type="button" data-delete-room="${r.id}">Delete</button>
          </div>
        </td>
      </tr>`).join("");
  } catch (err) {
    host.innerHTML = `<tr><td colspan="7" class="empty">${escapeHtml(err.message)}</td></tr>`;
    toast(err.message, "error");
  }
}

async function createRoom(event) {
  event.preventDefault();
  const amenities = qs("room-amenities").value.split(",").map((s) => s.trim()).filter(Boolean);
  try {
    const room = await api("/rooms", {
      method: "POST",
      body: {
        number: qs("room-number").value.trim(),
        room_type: qs("room-type").value,
        price_per_night: Number(qs("room-price").value),
        amenities,
      },
    });
    toast(`Room ${room.number} added`, "success");
    event.target.reset();
    await Promise.all([loadRooms(), loadAnalytics()]);
  } catch (err) {
    toast(err.message, "error");
  }
}

async function saveRoomPrice(id) {
  const price = Number(document.querySelector(`[data-room-price="${id}"]`).value);
  try {
    const room = await api(`/rooms/${id}`, { method: "PATCH", body: { price_per_night: price } });
    toast(`Room ${room.number} price set to ${money(room.price_per_night)}`, "success");
    await loadRooms();
  } catch (err) {
    toast(err.message, "error");
  }
}

async function deleteRoom(id) {
  if (!confirm(`Delete room #${id}? Rooms with booking history cannot be deleted.`)) return;
  try {
    await api(`/rooms/${id}`, { method: "DELETE" });
    toast(`Room #${id} deleted`, "success");
    await Promise.all([loadRooms(), loadAnalytics()]);
  } catch (err) {
    toast(err.message, "error");
  }
}

async function assignRoom(id) {
  const staffId = Number(document.querySelector(`[data-room-staff="${id}"]`).value);
  if (!staffId) { toast("Pick a housekeeping staff member first", "error"); return; }
  try {
    const room = await api(`/rooms/${id}/assign`, { method: "PATCH", body: { staff_id: staffId } });
    toast(`Room ${room.number} assigned to staff #${room.assigned_staff_id}`, "success");
    await loadRooms();
  } catch (err) {
    toast(err.message, "error");
  }
}

async function createStaff(event) {
  event.preventDefault();
  try {
    const body = {
      name: qs("staff-name").value.trim(),
      email: qs("staff-email").value.trim().toLowerCase(),
      role: qs("staff-role").value,
    };
    const password = qs("staff-password").value;
    if (password) body.password = password;
    const staff = await api("/staff", { method: "POST", body });
    toast(`Staff ${staff.name} added (${staff.role})`, "success");
    event.target.reset();
    await loadStaff();
    await loadRooms();
  } catch (err) {
    toast(err.message, "error");
  }
}

async function saveStaffRole(id) {
  const role = document.querySelector(`[data-staff-role="${id}"]`).value;
  try {
    const staff = await api(`/staff/${id}`, { method: "PATCH", body: { role } });
    toast(`${staff.name} is now ${staff.role}`, "success");
    await Promise.all([loadStaff(), loadRooms()]);
  } catch (err) {
    toast(err.message, "error");
  }
}

async function toggleStaff(id) {
  const current = staffCache.find((s) => s.id === Number(id));
  if (!current) return;
  try {
    const staff = await api(`/staff/${id}`, { method: "PATCH", body: { active: !current.active } });
    toast(`${staff.name} is now ${staff.active ? "active" : "inactive"}`, "success");
    await loadStaff();
  } catch (err) {
    toast(err.message, "error");
  }
}

async function deleteStaff(id) {
  if (!confirm(`Delete staff #${id}?`)) return;
  try {
    await api(`/staff/${id}`, { method: "DELETE" });
    toast(`Staff #${id} deleted`, "success");
    await Promise.all([loadStaff(), loadRooms()]);
  } catch (err) {
    toast(err.message, "error");
  }
}

function initAdmin() {
  ensureRole("admin");
  qs("refresh-analytics").addEventListener("click", loadAnalytics);
  qs("room-create-form").addEventListener("submit", createRoom);
  qs("staff-create-form").addEventListener("submit", createStaff);

  qs("pricing-rows").addEventListener("click", (event) => {
    const btn = event.target.closest("[data-save-rule]");
    if (btn) savePricingRule(btn.dataset.saveRule);
  });
  qs("admin-room-rows").addEventListener("click", (event) => {
    const save = event.target.closest("[data-save-room]");
    if (save) return saveRoomPrice(save.dataset.saveRoom);
    const del = event.target.closest("[data-delete-room]");
    if (del) return deleteRoom(del.dataset.deleteRoom);
    const assign = event.target.closest("[data-assign-room]");
    if (assign) return assignRoom(assign.dataset.assignRoom);
  });
  qs("admin-staff-rows").addEventListener("click", (event) => {
    const save = event.target.closest("[data-save-staff]");
    if (save) return saveStaffRole(save.dataset.saveStaff);
    const toggle = event.target.closest("[data-toggle-staff]");
    if (toggle) return toggleStaff(toggle.dataset.toggleStaff);
    const del = event.target.closest("[data-delete-staff]");
    if (del) return deleteStaff(del.dataset.deleteStaff);
  });

  Promise.all([loadAnalytics(), loadPricing(), loadStaff()]).then(loadRooms);
}

initAdmin();
