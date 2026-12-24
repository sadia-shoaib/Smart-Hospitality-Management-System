function initLoginPage(role) {
  const form = qs("login-form");
  if (!form) return;
  const portal = PORTALS[role];
  const submit = form.querySelector('button[type="submit"]');

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const email = qs("login-email").value.trim().toLowerCase();
    const password = qs("login-password").value;
    submit.disabled = true;
    try {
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
    } catch (err) {
      toast(err.message, "error");
    } finally {
      submit.disabled = false;
    }
  });
}
