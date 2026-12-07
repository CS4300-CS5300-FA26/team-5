"""
Per-visitor limits on pages that call IGDB or OpenAI, so a script can't use up the site's IGDB rate limit
or OpenAI budget. Each visitor (IP address) gets so many requests a minute per kind of page; past that
they get a 429 page until the minute is up. Counts live in Redis. If Redis is down, nobody is limited.
"""

import logging
import time

from django.conf import settings
from django.core.cache import cache
from django.shortcuts import render
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)

WINDOW = 60  # seconds


def over_limit(request, scope, per_minute):
    """Count this request against the visitor's limit for scope, and say whether it goes over."""
    if not settings.RATE_LIMIT_ENABLED:
        return False
    key = f"RateLimit_{scope}_{client_ip(request)}_{int(time.time() // WINDOW)}"
    try:
        cache.add(key, 0, WINDOW)
        count = cache.incr(key)
    except ValueError:  # the count expired between add and incr: a new minute started
        return False
    except RedisError:
        logger.warning("Redis failed while counting %s requests; not limiting them", scope, exc_info=True)
        return False
    return count > per_minute


def client_ip(request):
    """The visitor's address. Heroku's router adds it to the end of X-Forwarded-For; anything before
    that came from the visitor, who can write whatever they like there."""
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if settings.ON_HEROKU and forwarded:
        return forwarded.rsplit(",", 1)[-1].strip()
    return request.META.get("REMOTE_ADDR", "")


def too_many_requests(request):
    response = render(request, "games/too_many_requests.html", status=429)
    response["Retry-After"] = str(WINDOW)
    return response
