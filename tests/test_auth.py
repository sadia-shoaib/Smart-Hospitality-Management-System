"""Account registration and role-specific login flows."""
API = "/api/v1"


def test_guest_can_register_and_login(client):
    payload = {
        "name": "Ayesha Khan",
        "email": "Ayesha@Example.com",
        "phone": "+923001234567",
        "password": "secret123",
    }
    created = client.post(f"{API}/auth/guest/register", json=payload)
    assert created.status_code == 201, created.text
    account = created.json()["account"]
    assert account["email"] == "ayesha@example.com"
    assert account["role"] == "guest"
    assert "password" not in account

    assert client.post(f"{API}/auth/guest/register", json=payload).status_code == 409
    assert client.post(
        f"{API}/auth/guest/register",
        json=dict(payload, email="other@example.com", password="123"),
    ).status_code == 422

    login = client.post(
        f"{API}/auth/guest/login",
        json={"email": "ayesha@example.com", "password": "secret123"},
    )
    assert login.status_code == 200, login.text
    assert login.json()["account"]["name"] == "Ayesha Khan"
    assert client.post(
        f"{API}/auth/guest/login",
        json={"email": "ayesha@example.com", "password": "wrong-password"},
    ).status_code == 401
    assert client.post(
        f"{API}/auth/guest/login",
        json={"email": "missing@example.com", "password": "secret123"},
    ).status_code == 401


def test_demo_guest_account_can_login(client):
    r = client.post(
        f"{API}/auth/guest/login",
        json={"email": "guest@example.com", "password": "guest123"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["account"]["name"] == "Demo Guest"
    assert r.json()["account"]["role"] == "guest"


def test_each_staff_role_has_its_own_login_credentials(client):
    credentials = {
        "receptionist": ("reception@example.com", "frontdesk123"),
        "housekeeping": ("housekeeping@example.com", "housekeeping123"),
        "admin": ("admin@example.com", "admin123"),
    }
    for role, (email, password) in credentials.items():
        r = client.post(
            f"{API}/auth/staff/login",
            json={"email": email, "password": password, "role": role},
        )
        assert r.status_code == 200, r.text
        assert r.json()["account"]["role"] == role

    wrong_portal = client.post(
        f"{API}/auth/staff/login",
        json={"email": "admin@example.com", "password": "admin123", "role": "receptionist"},
    )
    assert wrong_portal.status_code == 401
    wrong_password = client.post(
        f"{API}/auth/staff/login",
        json={"email": "reception@example.com", "password": "nope", "role": "receptionist"},
    )
    assert wrong_password.status_code == 401
    guest_credentials = client.post(
        f"{API}/auth/staff/login",
        json={"email": "guest@example.com", "password": "secret123", "role": "admin"},
    )
    assert guest_credentials.status_code == 401


def test_admin_created_staff_can_login_and_deactivated_staff_cannot(client):
    created = client.post(
        f"{API}/staff",
        headers={"X-User-Role": "admin"},
        json={
            "name": "Maya Khan",
            "email": "maya@example.com",
            "role": "receptionist",
            "password": "maya-pass",
        },
    )
    assert created.status_code == 201, created.text
    staff_id = created.json()["id"]

    login = client.post(
        f"{API}/auth/staff/login",
        json={"email": "maya@example.com", "password": "maya-pass", "role": "receptionist"},
    )
    assert login.status_code == 200

    client.patch(
        f"{API}/staff/{staff_id}",
        headers={"X-User-Role": "admin"},
        json={"active": False},
    )
    blocked = client.post(
        f"{API}/auth/staff/login",
        json={"email": "maya@example.com", "password": "maya-pass", "role": "receptionist"},
    )
    assert blocked.status_code == 403

    default_password = client.post(
        f"{API}/staff",
        headers={"X-User-Role": "admin"},
        json={"name": "Default Pass", "email": "default@example.com", "role": "housekeeping"},
    )
    assert default_password.status_code == 201
    assert client.post(
        f"{API}/auth/staff/login",
        json={"email": "default@example.com", "password": "welcome123", "role": "housekeeping"},
    ).status_code == 200
