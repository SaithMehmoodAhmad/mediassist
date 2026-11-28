def test_register_login_and_me(client):
    r = client.post("/api/v1/auth/register", json={
        "username": "dr_test", "email": "dr.test@example.com",
        "password": "Strong-pass-123", "role": "doctor",
    })
    assert r.status_code in (200, 201)

    r = client.post("/api/v1/auth/login", data={"username": "dr_test", "password": "Strong-pass-123"})
    assert r.status_code == 200
    token = r.json()["access_token"]

    r = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert r.json()["username"] == "dr_test"


def test_wrong_password_is_generic(client):
    r = client.post("/api/v1/auth/login", data={"username": "dr_test", "password": "wrong-pass"})
    assert r.status_code == 401
    assert r.json()["detail"] == "Invalid username or password"


def test_protected_route_needs_token(client):
    assert client.get("/api/v1/patients").status_code == 401
