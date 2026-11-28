import time     #noqa
import logging

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware


# 1. Create logger
logger = logging.getLogger("request_logger")

# 2. Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(message)s"
)


# 3. Create middleware class
class RequestLoggingMiddleware(BaseHTTPMiddleware):

    async def dispatch(self, request: Request, call_next):

        # Record starting time
        start_time = time.perf_counter()

        # Collect request information
        method = request.method
        url = str(request.url)
        client_ip = request.client.host if request.client else "unknown"

        try:
            # Send request to the actual FastAPI application
            response = await call_next(request)

            # Calculate processing time
            duration_ms = round(
                (time.perf_counter() - start_time) * 1000, 2
            )

            # Record request information
            logger.info(
                f"{method} {url} | "
                f"Status: {response.status_code} | "
                f"Duration: {duration_ms}ms | "
                f"IP: {client_ip}"
            )

            # Add custom response header
            response.headers["X-Process-Time"] = f"{duration_ms}ms"

            return response

        except Exception:
            logger.exception(
                f"{method} {url} | Request failed | IP: {client_ip}"
            )
            raise