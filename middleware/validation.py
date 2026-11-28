# Reject requests that look suspicious before they reach endpoints

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware


class RequestValidationMiddleware(BaseHTTPMiddleware):
    """Validates and sanitizes incoming requests"""

    # Maximum allowed request body size (10MB)
    MAX_CONTENT_LENGTH = 10 * 1024 * 1024

    # Block these user agents (known bots/scrapers)
    BLOCKED_USER_AGENTS = ["scrapy", "sqlmap", "nikto"]     #noqa

    async def dispatch(self, request: Request, call_next):
        # 1. Check content length for POST/PUT requests
        if request.method in ("POST", "PUT", "PATCH"):
            content_length = request.headers.get("content-length")
            if content_length and int(content_length) > self.MAX_CONTENT_LENGTH:
                return JSONResponse(
                    status_code=413,  # 413 = Request Entity Too Large
                    content={"detail": "Request body too large"}
                )

        # 2. Check for blocked user agents
        user_agent = request.headers.get("user-agent", "").lower()
        for blocked in self.BLOCKED_USER_AGENTS:
            if blocked in user_agent:
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Access denied"}
                )

        # 3. Block suspicious paths (common attack paths)
        path = request.url.path.lower()
        suspicious = ["/wp-admin", "/phpMyAdmin", "/.env", "/config.php"]
        if any(s in path for s in suspicious):
            return JSONResponse(
                status_code=404,  # Return 404 to not reveal what's blocked
                content={"detail": "Not found"}
            )

        # All checks passed — proceed
        return await call_next(request)
