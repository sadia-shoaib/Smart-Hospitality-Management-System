async function performLogin(role, email, password) {
  const portal = PORTALS[role];
  const result = role === "guest"
    ? await api("/auth/guest/login", { method: "POST", role: "", body: { email, password } })
    : await api("/auth/staff/login", { method: "POST", role: "", body: { email, password, role } });
  setRole(role);
  if (role === "guest") {
    setGuestProfile({
      id: result.account.id,
      name: result.account.name,
      email: result.account.email,
      phone: result.account.phone,
      account: true,
    });
  }
  toast(result.message, "success");
  window.location.href = portal ? portal.home : "/";
  return result;
}

function bindPasswordToggles() {
  document.querySelectorAll("[data-toggle-password]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const input = qs(btn.dataset.togglePassword);
      if (!input) return;
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      btn.textContent = show ? "Hide" : "Show";
      btn.setAttribute("aria-label", show ? "Hide password" : "Show password");
    });
  });
}

function initLoginPage(role) {
  const form = qs("login-form");
  if (!form) return;
  const submit = form.querySelector('button[type="submit"]');

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const email = qs("login-email").value.trim().toLowerCase();
    const password = qs("login-password").value;
    submit.disabled = true;
    try {
      await performLogin(role, email, password);
    } catch (err) {
      toast(err.message, "error");
    } finally {
      submit.disabled = false;
    }
  });

  document.querySelectorAll("[data-demo-email]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      qs("login-email").value = btn.dataset.demoEmail;
      qs("login-password").value = btn.dataset.demoPassword;
      btn.disabled = true;
      try {
        await performLogin(role, btn.dataset.demoEmail, btn.dataset.demoPassword);
      } catch (err) {
        toast(err.message, "error");
      } finally {
        btn.disabled = false;
      }
    });
  });

  bindPasswordToggles();
}

function initPortalHub() {
  document.querySelectorAll("[data-demo-role]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      try {
        await performLogin(btn.dataset.demoRole, btn.dataset.demoEmail, btn.dataset.demoPassword);
      } catch (err) {
        toast(err.message, "error");
      } finally {
        btn.disabled = false;
      }
    });
  });
}
