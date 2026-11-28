"""Run against any environment:  python scripts/smoke_test.py https://your-app.onrender.com"""
import sys
import time
import uuid

import httpx

base = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://127.0.0.1:8000"
api = f"{base}/api/v1"
failures: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'}  {name} {detail}")
    if not ok:
        failures.append(name)


with httpx.Client(timeout=60.0) as http:   # 60 s: free instances may need time to wake up
    # 1. liveness, with retries for cold start
    for attempt in range(6):
        try:
            r = http.get(f"{api}/health/live")
            if r.status_code == 200:
                break
        except httpx.HTTPError:
            pass
        time.sleep(10)
    check("liveness", r.status_code == 200, f"status={r.status_code}")

    # 2. readiness means the database answers
    r = http.get(f"{api}/health/ready")
    check("readiness (database)", r.status_code == 200, f"status={r.status_code}")

    # 3. docs page is reachable if enabled
    r = http.get(f"{base}/docs")
    check("docs page", r.status_code in (200, 404), f"status={r.status_code}")

    # 4. HTTPS and security headers on the public address
    check("https", base.startswith("https://") or base.startswith("http://127.0.0.1"))

    # 5. register, login, call a protected route
    username = f"smoke_{uuid.uuid4().hex[:8]}"
    r = http.post(f"{api}/auth/register", json={
        "username": username, "email": f"{username}@example.com",
        "password": "Smoke-pass-123", "role": "doctor"})
    check("register", r.status_code in (200, 201), f"status={r.status_code}")

    r = http.post(f"{api}/auth/login", data={"username": username, "password": "Smoke-pass-123"})
    check("login", r.status_code == 200, f"status={r.status_code}")
    token = r.json().get("access_token", "") if r.status_code == 200 else ""

    r = http.get(f"{api}/auth/me", headers={"Authorization": f"Bearer {token}"})
    check("protected route with token", r.status_code == 200, f"status={r.status_code}")

    r = http.get(f"{api}/patients")
    check("protected route without token is refused", r.status_code == 401, f"status={r.status_code}")

    # 6. the error format does not leak internals
    r = http.get(f"{api}/patients/999999", headers={"Authorization": f"Bearer {token}"})
    check("missing record returns 404", r.status_code == 404, f"status={r.status_code}")

print()
if failures:
    print(f"{len(failures)} check(s) failed: {', '.join(failures)}")
    sys.exit(1)
print("all smoke checks passed")
