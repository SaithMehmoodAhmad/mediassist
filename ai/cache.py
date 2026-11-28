from datetime import datetime, timedelta,timezone       #noqa
from typing import Optional

# In-memory cache (use Redis in production)
# Structure: {patient_id: {"summary": "...", "expires_at": datetime}}
summary_cache: dict = {}


def get_cached_summary(patient_id: int) -> Optional[str]:       #noqa
    """Get cached summary if it exists and hasn't expired"""
    cached = summary_cache.get(patient_id)
    if not cached:
        return None
    if datetime.now(timezone.utc) > cached["expires_at"]:        #noqa
        del summary_cache[patient_id]  # Remove expired entry
        return None
    return cached["summary"]


def cache_summary(patient_id: int, summary: str, ttl_minutes: int = 60):
    """Store summary in cache for ttl_minutes"""
    summary_cache[patient_id] = {
        "summary": summary,
        "cached_at": datetime.now(timezone.utc),     #noqa
        "expires_at": datetime.now(timezone.utc) + timedelta(minutes=ttl_minutes)        #noqa
    }


def invalidate_summary_cache(patient_id: int):
    """Remove cached summary when patient records are updated"""
    summary_cache.pop(patient_id, None)
