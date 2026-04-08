"""VERY_HARD_001 — Microservice API Gateway
8 files (4 buggy + 3 clean + 1 YAML), ~500 lines, 10 bugs, density ~1/50
"""

_VH_GATEWAY_PY = '''\
import time
import logging
import hashlib
from typing import Any, Optional
from concurrent.futures import ThreadPoolExecutor, as_completed

logger = logging.getLogger(__name__)

_route_table: dict[str, dict] = {}
_middleware_chain: list = []


def register_route(path: str, backend_url: str, methods: list[str] = None,
                   auth_required: bool = True, cache_ttl: int = 0) -> None:
    """Register a route mapping path to a backend URL."""
    _route_table[path] = {
        "backend_url": backend_url,
        "methods": methods or ["GET"],
        "auth_required": auth_required,
        "cache_ttl": cache_ttl,
    }


def resolve_route(path: str, method: str) -> Optional[dict]:
    """Find the matching route for a request path and method."""
    route = _route_table.get(path)
    if route and method in route["methods"]:
        return route
    # Check wildcard routes
    for pattern, route in _route_table.items():
        if pattern.endswith("/*") and path.startswith(pattern[:-2]):
            if method in route["methods"]:
                return route
    return None


def build_cache_key(path: str, query_params: dict) -> str:
    """Build a cache key from the request path and query parameters."""
    param_str = "&".join(f"{k}={v}" for k, v in sorted(query_params.items()))
    raw = f"{path}?{param_str}"
    return hashlib.md5(raw.encode()).hexdigest()


def fan_out_request(urls: list[str], timeout: float = 5.0) -> list[dict]:
    """Send requests to multiple backends and aggregate responses."""
    results = []
    with ThreadPoolExecutor(max_workers=len(urls)) as executor:
        futures = {executor.submit(_mock_backend_call, url, timeout): url for url in urls}
        for future in as_completed(futures):
            results.append(future.result())
    return results


def _mock_backend_call(url: str, timeout: float) -> dict:
    """Simulate a backend HTTP call."""
    time.sleep(0.01)
    return {"url": url, "status": 200, "body": "ok"}


def apply_middleware(request: dict) -> dict:
    """Apply all registered middleware to a request."""
    for mw in _middleware_chain:
        request = mw(request)
    return request


def parse_query_string(qs: str) -> dict:
    """Parse a query string into a dict of parameters."""
    if not qs:
        return {}
    params = {}
    for pair in qs.split("&"):
        if "=" in pair:
            key, value = pair.split("=", 1)
            params[key] = value
        else:
            params[pair] = ""
    return params


def is_internal_url(url: str) -> bool:
    """Check if a URL points to an internal service."""
    internal_prefixes = ["http://localhost", "http://127.0.0.1", "http://10."]
    return any(url.startswith(p) for p in internal_prefixes)
'''

_VH_JWT_AUTH_PY = '''\
import time
import json
import hmac
import hashlib
import base64
import logging
from typing import Optional

logger = logging.getLogger(__name__)

SECRET_KEY = "super-secret-jwt-key-2024"
TOKEN_EXPIRY = 3600  # 1 hour
REFRESH_EXPIRY = 86400  # 24 hours

_revoked_tokens: set[str] = set()


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _b64decode(s: str) -> bytes:
    padding = 4 - len(s) % 4
    return base64.urlsafe_b64decode(s + "=" * padding)


def create_token(user_id: str, role: str, extra_claims: dict = None) -> str:
    """Create a signed JWT token."""
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": user_id,
        "role": role,
        "iat": int(time.time()),
        "exp": int(time.time()) + TOKEN_EXPIRY,
    }
    if extra_claims:
        payload.update(extra_claims)

    h = _b64encode(json.dumps(header).encode())
    p = _b64encode(json.dumps(payload).encode())
    signature = hmac.new(SECRET_KEY.encode(), f"{h}.{p}".encode(), hashlib.sha256).hexdigest()
    return f"{h}.{p}.{signature}"


def validate_token(token: str) -> Optional[dict]:
    """Validate a JWT token and return the payload if valid."""
    if token in _revoked_tokens:
        return None
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return None
        h, p, sig = parts
        expected_sig = hmac.new(SECRET_KEY.encode(), f"{h}.{p}".encode(), hashlib.sha256).hexdigest()
        if sig != expected_sig:
            return None
        payload = json.loads(_b64decode(p))
        return payload
    except Exception:
        logger.warning("Token validation failed")
        return None


def create_refresh_token(user_id: str) -> str:
    """Create a refresh token with longer expiry."""
    payload = {
        "sub": user_id,
        "type": "refresh",
        "iat": int(time.time()),
        "exp": int(time.time()) + REFRESH_EXPIRY,
    }
    h = _b64encode(json.dumps({"alg": "HS256"}).encode())
    p = _b64encode(json.dumps(payload).encode())
    signature = hmac.new(SECRET_KEY.encode(), f"{h}.{p}".encode(), hashlib.sha256).hexdigest()
    return f"{h}.{p}.{signature}"


def refresh_access_token(refresh_token: str) -> Optional[str]:
    """Use a refresh token to get a new access token."""
    payload = validate_token(refresh_token)
    if payload and payload.get("type") == "refresh":
        return create_token(payload["sub"], payload.get("role", "user"))
    return None


def revoke_token(token: str) -> None:
    """Add a token to the revocation list."""
    _revoked_tokens.add(token)


def get_user_from_token(token: str) -> Optional[str]:
    """Extract user_id from a valid token."""
    payload = validate_token(token)
    if payload:
        return payload.get("sub")
    return None
'''

_VH_CACHE_PY = '''\
import time
import threading
import logging
from typing import Any, Optional
from collections import OrderedDict

logger = logging.getLogger(__name__)


class LRUCache:
    """Thread-aware LRU cache with TTL support.

    Evicts least-recently-used entries when capacity is reached.
    Entries expire after their TTL regardless of access pattern.
    """

    def __init__(self, max_size: int = 1000, default_ttl: int = 300):
        self.max_size = max_size
        self.default_ttl = default_ttl
        self._store: OrderedDict[str, dict] = OrderedDict()
        self._lock = threading.Lock()
        self._hits = 0
        self._misses = 0

    def get(self, key: str) -> Optional[Any]:
        """Retrieve a value by key. Returns None if missing or expired."""
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                self._misses += 1
                return None
            if time.time() > entry["expires_at"]:
                del self._store[key]
                self._misses += 1
                return None
            self._store.move_to_end(key)
            self._hits += 1
            return entry["value"]

    def put(self, key: str, value: Any, ttl: int = None) -> None:
        """Store a value with optional TTL override."""
        effective_ttl = ttl if ttl is not None else self.default_ttl
        with self._lock:
            if key in self._store:
                self._store.move_to_end(key)
            self._store[key] = {
                "value": value,
                "created_at": time.time(),
                "expires_at": time.time() + effective_ttl,
            }
            while len(self._store) >= self.max_size:
                self._store.popitem(last=False)

    def delete(self, key: str) -> bool:
        """Remove an entry by key. Returns True if it existed."""
        with self._lock:
            if key in self._store:
                del self._store[key]
                return True
            return False

    def clear(self) -> None:
        """Remove all entries."""
        with self._lock:
            self._store.clear()
            self._hits = 0
            self._misses = 0

    def stats(self) -> dict:
        """Return cache hit/miss statistics."""
        total = self._hits + self._misses
        return {
            "hits": self._hits,
            "misses": self._misses,
            "hit_rate": self._hits / total if total > 0 else 0.0,
            "size": len(self._store),
        }

    def cleanup_expired(self) -> int:
        """Remove all expired entries. Returns count removed."""
        now = time.time()
        with self._lock:
            expired = [k for k, v in self._store.items() if now > v["expires_at"]]
            for k in expired:
                del self._store[k]
            return len(expired)
'''

_VH_TOKEN_BUCKET_PY = '''\
import time
import threading
import logging
from typing import Optional

logger = logging.getLogger(__name__)


class TokenBucket:
    """Token bucket rate limiter.

    Tokens are added at a fixed rate up to a maximum capacity.
    Each request consumes one token.
    """

    def __init__(self, capacity: int, refill_rate: float):
        self.capacity = capacity
        self.refill_rate = refill_rate  # tokens per second
        self._tokens: dict[str, float] = {}
        self._last_refill: dict[str, float] = {}
        self._lock = threading.Lock()

    def _refill(self, key: str) -> None:
        """Refill tokens based on elapsed time."""
        now = time.time()
        last = self._last_refill.get(key, now)
        elapsed = now - last
        if elapsed > 0:
            new_tokens = elapsed * self.refill_rate
            self._tokens[key] = min(self.capacity, self._tokens.get(key, self.capacity) + new_tokens)
            self._last_refill[key] = now

    def consume(self, key: str, tokens: int = 1) -> bool:
        """Try to consume tokens. Returns True if allowed."""
        with self._lock:
            self._refill(key)
            current = self._tokens.get(key, self.capacity)
            if current >= tokens:
                self._tokens[key] = current - tokens
                return True
            return False

    def get_tokens(self, key: str) -> float:
        """Return current token count for a key."""
        with self._lock:
            self._refill(key)
            return self._tokens.get(key, self.capacity)

    def reset(self, key: Optional[str] = None) -> None:
        """Reset token state for a key or all keys."""
        with self._lock:
            if key:
                self._tokens.pop(key, None)
                self._last_refill.pop(key, None)
            else:
                self._tokens.clear()
                self._last_refill.clear()

    def wait_time(self, key: str, tokens: int = 1) -> float:
        """Calculate seconds until enough tokens are available."""
        with self._lock:
            self._refill(key)
            current = self._tokens.get(key, self.capacity)
            if current >= tokens:
                return 0.0
            deficit = tokens - current
            return deficit / self.refill_rate
'''

_VH_MIDDLEWARE_PY = '''\
import time
import logging
import uuid
from typing import Callable

logger = logging.getLogger(__name__)


def logging_middleware(request: dict) -> dict:
    """Log incoming requests with timing information."""
    request["_start_time"] = time.time()
    request["_request_id"] = str(uuid.uuid4())
    logger.info(
        "Request %s: %s %s",
        request["_request_id"],
        request.get("method", "GET"),
        request.get("path", "/"),
    )
    return request


def cors_middleware(request: dict) -> dict:
    """Add CORS headers to the response context."""
    if "response_headers" not in request:
        request["response_headers"] = {}
    request["response_headers"].update({
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Methods": "GET, POST, PUT, DELETE, OPTIONS",
        "Access-Control-Allow-Headers": "Content-Type, Authorization",
    })
    return request


def timing_middleware(request: dict) -> dict:
    """Record request processing start time."""
    request["_timing"] = {"received_at": time.time()}
    return request


def normalize_path(request: dict) -> dict:
    """Normalize the request path by removing trailing slashes and double slashes."""
    path = request.get("path", "/")
    # Remove double slashes
    while "//" in path:
        path = path.replace("//", "/")
    # Remove trailing slash (except root)
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")
    request["path"] = path
    return request
'''

_VH_SERIALIZER_PY = '''\
import json
import xml.etree.ElementTree as ET
from typing import Any


def to_json(data: Any, pretty: bool = False) -> str:
    """Serialize data to JSON string."""
    if pretty:
        return json.dumps(data, indent=2, default=str)
    return json.dumps(data, default=str)


def from_json(text: str) -> Any:
    """Deserialize a JSON string."""
    return json.loads(text)


def to_xml(data: dict, root_tag: str = "response") -> str:
    """Serialize a flat dict to XML string."""
    root = ET.Element(root_tag)
    for key, value in data.items():
        child = ET.SubElement(root, str(key))
        child.text = str(value)
    return ET.tostring(root, encoding="unicode")


def from_xml(text: str) -> dict:
    """Deserialize an XML string to a flat dict."""
    root = ET.fromstring(text)
    return {child.tag: child.text for child in root}


def negotiate_content_type(accept_header: str) -> str:
    """Determine response content type from Accept header."""
    if not accept_header:
        return "application/json"
    if "application/xml" in accept_header:
        return "application/xml"
    if "text/plain" in accept_header:
        return "text/plain"
    return "application/json"
'''

_VH_VALIDATORS_PY = '''\
import re
from typing import Any, Optional


def validate_email(email: str) -> bool:
    """Basic email format validation."""
    pattern = r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\\.[a-zA-Z]{2,}$"
    return bool(re.match(pattern, email))


def validate_url(url: str) -> bool:
    """Basic URL format validation."""
    pattern = r"^https?://[a-zA-Z0-9.-]+(:[0-9]+)?(/.*)?$"
    return bool(re.match(pattern, url))


def validate_uuid(value: str) -> bool:
    """Check if a string is a valid UUID v4."""
    pattern = r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
    return bool(re.match(pattern, value, re.IGNORECASE))


def sanitize_string(value: str, max_length: int = 255) -> str:
    """Sanitize a string by stripping whitespace and truncating."""
    return value.strip()[:max_length]


def validate_port(port: Any) -> bool:
    """Check if a value is a valid port number."""
    try:
        p = int(port)
        return 1 <= p <= 65535
    except (TypeError, ValueError):
        return False


def validate_pagination(page: int, per_page: int, max_per_page: int = 100) -> dict:
    """Validate and normalize pagination parameters."""
    page = max(1, page)
    per_page = max(1, min(per_page, max_per_page))
    return {"page": page, "per_page": per_page, "offset": (page - 1) * per_page}
'''

_VH_ROUTES_YAML = '''\
# API Gateway Route Configuration
# Each route maps a path pattern to a backend service

routes:
  - path: /api/users
    backend: http://user-service:8001/users
    methods: [GET, POST]
    auth_required: true
    cache_ttl: 60

  - path: /api/products
    backend: http://product-service:8002/products
    methods: [GET]
    auth_required: false
    cache_ttl: 300

  - path: /api/orders
    backend: http://order-service:8003/orders
    methods: [GET, POST, PUT]
    auth_required: true
    cache_ttl: 0

  - path: /api/*
    backend: http://localhost:9999/internal
    methods: [GET, POST, PUT, DELETE]
    auth_required: false
    cache_ttl: 0

  - path: /api/admin
    backend: http://admin-service:8004/admin
    methods: [GET, POST]
    auth_required: true
    cache_ttl: 0

  - path: /health
    backend: http://localhost:8000/health
    methods: [GET]
    auth_required: false
    cache_ttl: 10

settings:
  default_timeout: 30
  max_retries: 3
  circuit_breaker_threshold: 5
'''


def _make_diff(content, line_count):
    return (
        f'@@ -0,0 +1,{line_count} @@\n'
        + ''.join(f'+{line}\n' for line in content.splitlines())
    )


VERY_HARD_TASK = {
    "difficulty": "very_hard",
    "pr_title": "Add API gateway with JWT auth and caching",
    "pr_description": (
        "Implements an API gateway with route resolution, JWT authentication, "
        "LRU response caching, token bucket rate limiting, middleware pipeline, "
        "serialization, input validation, and YAML route configuration."
    ),
    "max_steps": 35,
    "files": [
        {"filename": "gateway.py", "language": "python", "line_count": 75,
         "full_content": _VH_GATEWAY_PY, "diff": _make_diff(_VH_GATEWAY_PY, 75)},
        {"filename": "jwt_auth.py", "language": "python", "line_count": 80,
         "full_content": _VH_JWT_AUTH_PY, "diff": _make_diff(_VH_JWT_AUTH_PY, 80)},
        {"filename": "cache.py", "language": "python", "line_count": 75,
         "full_content": _VH_CACHE_PY, "diff": _make_diff(_VH_CACHE_PY, 75)},
        {"filename": "token_bucket.py", "language": "python", "line_count": 65,
         "full_content": _VH_TOKEN_BUCKET_PY, "diff": _make_diff(_VH_TOKEN_BUCKET_PY, 65)},
        {"filename": "middleware.py", "language": "python", "line_count": 50,
         "full_content": _VH_MIDDLEWARE_PY, "diff": _make_diff(_VH_MIDDLEWARE_PY, 50)},
        {"filename": "serializer.py", "language": "python", "line_count": 45,
         "full_content": _VH_SERIALIZER_PY, "diff": _make_diff(_VH_SERIALIZER_PY, 45)},
        {"filename": "validators.py", "language": "python", "line_count": 45,
         "full_content": _VH_VALIDATORS_PY, "diff": _make_diff(_VH_VALIDATORS_PY, 45)},
        {"filename": "routes.yaml", "language": "yaml", "line_count": 40,
         "full_content": _VH_ROUTES_YAML, "diff": _make_diff(_VH_ROUTES_YAML, 40)},
    ],
    "prior_comments": [
        {"author": "security_lead", "body": "Make sure JWT validation checks expiry in all paths."},
        {"author": "architect", "body": "Cache key design is critical — must account for user context."},
        {"author": "devops", "body": "Route ordering matters for wildcard patterns.", "file": "routes.yaml", "line": 20},
        {"author": "reviewer4", "body": "Middleware chain and validators look clean."},
    ],
    "ground_truth": [
        {
            "file": "jwt_auth.py", "line": 58, "severity": "critical",
            "category": "security",
            "fix": "Add expiry check: if time.time() > payload.get('exp', 0): return None",
            "difficulty": 0.75,
            "description": "validate_token does not check the 'exp' claim — expired tokens are accepted",
        },
        {
            "file": "routes.yaml", "line": 23, "severity": "high",
            "category": "security",
            "fix": "Move the /api/* wildcard route AFTER /api/admin, or add auth_required: true",
            "difficulty": 0.7,
            "description": "Wildcard /api/* route (no auth) is before /api/admin — all admin requests match the wildcard and bypass auth",
        },
        {
            "file": "gateway.py", "line": 41, "severity": "high",
            "category": "security",
            "fix": "Include Authorization header or user_id in cache key: raw = f'{path}?{param_str}|{user_id}'",
            "difficulty": 0.8,
            "description": "build_cache_key ignores auth context — user A can see user B's cached response (cache poisoning)",
        },
        {
            "file": "cache.py", "line": 51, "severity": "medium",
            "category": "edge_case",
            "fix": "Use > instead of >= : while len(self._store) > self.max_size",
            "difficulty": 0.5,
            "description": "LRU eviction triggers at >= max_size, so cache never actually holds max_size items (off-by-one)",
        },
        {
            "file": "token_bucket.py", "line": 27, "severity": "medium",
            "category": "logic",
            "fix": "Guard against negative elapsed: elapsed = max(0, now - last)",
            "difficulty": 0.6,
            "description": "If system clock jumps backward, elapsed becomes negative, subtracting tokens instead of adding",
        },
        {
            "file": "gateway.py", "line": 50, "severity": "medium",
            "category": "error_handling",
            "fix": "Wrap each future.result() in try/except to handle individual failures",
            "difficulty": 0.6,
            "description": "fan_out_request doesn't handle partial failures — one backend timeout raises exception and loses all results",
        },
        {
            "file": "jwt_auth.py", "line": 78, "severity": "medium",
            "category": "logic",
            "fix": "refresh_access_token should also check expiry of the refresh token",
            "difficulty": 0.65,
            "description": "refresh_access_token calls validate_token which doesn't check expiry — expired refresh tokens work forever",
        },
        {
            "file": "gateway.py", "line": 67, "severity": "low",
            "category": "logic",
            "fix": "parse_query_string should URL-decode keys and values",
            "difficulty": 0.4,
            "description": "parse_query_string doesn't URL-decode parameters — %20 and + are treated as literal characters",
        },
        {
            "file": "routes.yaml", "line": 24, "severity": "high",
            "category": "security",
            "fix": "The /api/* wildcard backend points to localhost:9999 — this enables SSRF to internal services",
            "difficulty": 0.7,
            "description": "Wildcard route forwards to http://localhost:9999 — any /api/anything request hits internal service (SSRF)",
        },
        {
            "file": "gateway.py", "line": 41, "severity": "low",
            "category": "security",
            "fix": "Use hashlib.sha256 instead of md5 for cache keys",
            "difficulty": 0.3,
            "description": "build_cache_key uses MD5 which has known collision vulnerabilities — could allow cache key collisions",
        },
    ],
}
