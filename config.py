"""Configuration for the Tennis Abstract Scraper. Everything can be set with an environment
variable; the defaults work out of the box.

    PORT                    port the API listens on (default 8000)
    TENNIS_ABSTRACT_PROXY   optional proxy URL, e.g. http://user:pass@host:port (default: none:
                            requests go out from your own connection, and Tennis Abstract answers
                            it). The site allows 3 player, tournament or season pages per 10
                            seconds per address, so without a proxy those pages wait their turn,
                            4 seconds apart. A rotating proxy (a new IP per connection) skips the
                            wait: each such page then leaves through a fresh connection.
    CACHE                   0 fetches anew on every call (default 1: an answer is kept in memory for
                            a while)

Everything else below is a plain constant with a working default.
"""
import os

PORT = int(os.environ.get("PORT", "8000"))

TENNIS_ABSTRACT_PROXY = os.environ.get("TENNIS_ABSTRACT_PROXY") or None


# ---- what the code reads off config: defaults for a direct run ----
CACHE_ENABLED = os.environ.get("CACHE", "1").lower() not in ("0", "false", "no", "off")   # answers kept in memory for a while (cache.py)
MAX_RETRIES = 3
RETRY_BACKOFF = 2
TENNIS_ABSTRACT_CGI_MAX_WAIT_S = 2.0
TENNIS_ABSTRACT_CGI_REST_S = 13.0
TENNIS_ABSTRACT_CGI_SPACING_S = 4.0
TENNIS_ABSTRACT_EXIT = TENNIS_ABSTRACT_PROXY      # the exit every session leaves through: your proxy, or direct
TENNIS_ABSTRACT_OVERFLOW_EXIT = TENNIS_ABSTRACT_PROXY      # the service's 'datacenter:isp' exit: in a direct run, your proxy, or direct
