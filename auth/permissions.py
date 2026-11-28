# Central permission matrix for MediAssist

PERMISSIONS = {
    "admin": {
        "patients": ["create", "read", "update", "delete"],
        "records": ["create", "read", "update", "delete"],
        "users": ["create", "read", "update", "delete"],
        "appointments": ["create", "read", "update", "delete"],
    },

    "doctor": {
        "patients": ["create", "read", "update"],
        "records": ["create", "read", "update"],
        "users": [],
        "appointments": ["read", "update"],
    },

    "nurse": {
        "patients": ["read", "update"],
        "records": ["create", "read"],
        "users": [],
        "appointments": ["read", "update"],
    },

    "patient": {
        "patients": ["read_own"],
        "records": ["read_own"],
        "users": [],
        "appointments": ["read_own"],
    },
}


def has_permission(role: str, resource: str, action: str) -> bool:
    """Check whether a role has permission for an action."""

    role_permissions = PERMISSIONS.get(role, {})

    allowed_actions = role_permissions.get(resource, [])

    return action in allowed_actions