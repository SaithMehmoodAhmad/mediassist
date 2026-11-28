# test_auth.py — Test the complete auth system

import requests

BASE_URL = "http://localhost:8000"


def test_auth_flow():
    """Test the complete authentication flow"""

    # 1. Register a new user
    print("1. Registering user...")
    register_response = requests.post(f"{BASE_URL}/auth/register/", json={
        "username": "dr_ali",
        "email": "dr.ali@hospital.com",
        "password": "SecurePass123!",
        "role": "doctor"
    })
    print(f"Register: {register_response.status_code} - {register_response.json()}")

    # 2. Login
    print("\n2. Logging in...")
    login_response = requests.post(
        f"{BASE_URL}/auth/login",
        data={  # IMPORTANT: use data= not json= for form data!
            "username": "dr_ali",
            "password": "SecurePass123!"
        }
    )
    login_data = login_response.json()
    token = login_data.get("access_token")
    print(f"Login: {login_response.status_code}")
    print(f"Token: {token[:50]}...")

    # 3. Access protected route with token
    print("\n3. Accessing protected route...")
    headers = {"Authorization": f"Bearer {token}"}  # Include token in header
    patients_response = requests.get(f"{BASE_URL}/patients/", headers=headers)
    print(f"Patients: {patients_response.status_code}")

    # 4. Access without token (should fail)
    print("\n4. Accessing without token...")
    no_auth_response = requests.get(f"{BASE_URL}/patients/")
    print(f"No auth: {no_auth_response.status_code}")  # Should be 401

    # 5. Get current user info
    print("\n5. Getting /me/...")
    me_response = requests.get(f"{BASE_URL}/auth/me/", headers=headers)
    print(f"Me: {me_response.json()}")


if __name__ == "__main__":
    test_auth_flow()