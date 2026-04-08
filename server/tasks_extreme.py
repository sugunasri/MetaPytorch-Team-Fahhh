"""EXTREME_001 — Distributed Payment Processing System
10 files (5 buggy + 3 clean + 1 SQL + 1 TypeScript), ~700 lines, 13 bugs, density ~1/54
"""

_EX_PAYMENT_PROCESSOR_PY = '''\
import time
import uuid
import logging
from typing import Any, Optional
from enum import Enum

logger = logging.getLogger(__name__)


class TxnStatus(Enum):
    PENDING = "pending"
    AUTHORIZED = "authorized"
    COMPLETED = "completed"
    FAILED = "failed"
    REFUNDED = "refunded"


# Valid state transitions
VALID_TRANSITIONS = {
    TxnStatus.PENDING: {TxnStatus.AUTHORIZED, TxnStatus.FAILED},
    TxnStatus.AUTHORIZED: {TxnStatus.COMPLETED, TxnStatus.FAILED},
    TxnStatus.COMPLETED: {TxnStatus.REFUNDED},
    TxnStatus.FAILED: set(),
    TxnStatus.REFUNDED: set(),
}

_transactions: dict[str, dict] = {}


def create_transaction(user_id: str, amount: float, currency: str,
                       idempotency_key: str = None) -> dict:
    """Create a new payment transaction."""
    txn_id = str(uuid.uuid4())
    txn = {
        "txn_id": txn_id,
        "user_id": user_id,
        "amount": amount,
        "currency": currency,
        "status": TxnStatus.PENDING,
        "idempotency_key": idempotency_key,
        "created_at": time.time(),
        "updated_at": time.time(),
        "metadata": {},
    }
    _transactions[txn_id] = txn
    logger.info("Created transaction %s for user %s: %s %s",
                txn_id, user_id, amount, currency)
    return txn


def transition_status(txn_id: str, new_status: TxnStatus) -> dict:
    """Transition a transaction to a new status."""
    txn = _transactions.get(txn_id)
    if not txn:
        raise ValueError(f"Transaction {txn_id} not found")

    current = txn["status"]
    if new_status not in VALID_TRANSITIONS.get(current, set()):
        raise ValueError(
            f"Invalid transition: {current.value} -> {new_status.value}"
        )

    txn["status"] = new_status
    txn["updated_at"] = time.time()
    logger.info("Transaction %s: %s -> %s", txn_id, current.value, new_status.value)
    return txn


def process_payment(txn_id: str) -> dict:
    """Process a pending payment through authorization and completion."""
    txn = _transactions.get(txn_id)
    if not txn:
        raise ValueError(f"Transaction {txn_id} not found")

    try:
        transition_status(txn_id, TxnStatus.AUTHORIZED)
        _charge_payment_provider(txn)
        transition_status(txn_id, TxnStatus.COMPLETED)
        return {"status": "success", "txn_id": txn_id}
    except Exception as e:
        txn["status"] = TxnStatus.FAILED
        txn["updated_at"] = time.time()
        logger.error("Payment failed for %s: %s", txn_id, e)
        return {"status": "failed", "txn_id": txn_id, "error": str(e)}


def process_refund(txn_id: str, refund_amount: float = None) -> dict:
    """Process a refund for a completed transaction."""
    txn = _transactions.get(txn_id)
    if not txn:
        raise ValueError(f"Transaction {txn_id} not found")

    amount = refund_amount if refund_amount is not None else txn["amount"]
    if amount > txn["amount"]:
        raise ValueError("Refund amount exceeds original transaction")

    transition_status(txn_id, TxnStatus.REFUNDED)
    txn["metadata"]["refund_amount"] = amount
    return {"status": "refunded", "txn_id": txn_id, "refund_amount": amount}


def get_transaction(txn_id: str) -> Optional[dict]:
    """Retrieve a transaction by ID."""
    return _transactions.get(txn_id)


def list_user_transactions(user_id: str, status: TxnStatus = None) -> list[dict]:
    """List all transactions for a user, optionally filtered by status."""
    results = []
    for txn in _transactions.values():
        if txn["user_id"] == user_id:
            if status is None or txn["status"] == status:
                results.append(txn)
    return sorted(results, key=lambda t: t["created_at"], reverse=True)


def _charge_payment_provider(txn: dict) -> None:
    """Simulate charging via external payment provider."""
    time.sleep(0.01)
    if txn["amount"] <= 0:
        raise ValueError("Invalid amount")
'''

_EX_IDEMPOTENCY_PY = '''\
import time
import hashlib
import logging
from typing import Any, Optional

logger = logging.getLogger(__name__)

# Stores: key -> {"response": ..., "created_at": ..., "expires_at": ...}
_idempotency_store: dict[str, dict] = {}

IDEMPOTENCY_TTL = 86400  # 24 hours


def check_idempotency(key: str) -> Optional[dict]:
    """Check if an idempotency key has been seen before.

    Returns the stored response if the key exists and hasn't expired.
    """
    if key in _idempotency_store:
        entry = _idempotency_store[key]
        if time.time() < entry["expires_at"]:
            logger.info("Idempotency hit for key: %s", key)
            return entry["response"]
    return None


def store_idempotency(key: str, response: dict) -> None:
    """Store a response for an idempotency key."""
    _idempotency_store[key] = {
        "response": response,
        "created_at": time.time(),
        "expires_at": time.time() + IDEMPOTENCY_TTL,
    }


def cleanup_expired_keys() -> int:
    """Remove expired idempotency keys. Returns count removed."""
    now = time.time()
    expired = [k for k, v in _idempotency_store.items() if now >= v["expires_at"]]
    for k in expired:
        del _idempotency_store[k]
    return len(expired)


def compare_keys(provided_key: str, stored_key: str) -> bool:
    """Compare an incoming idempotency key with a stored one.

    Uses direct comparison for efficiency.
    """
    return provided_key == stored_key


def generate_idempotency_key(user_id: str, amount: float, currency: str) -> str:
    """Generate a deterministic idempotency key from transaction parameters."""
    raw = f"{user_id}:{amount}:{currency}:{int(time.time() / 3600)}"
    return hashlib.sha256(raw.encode()).hexdigest()
'''

_EX_WEBHOOK_SENDER_PY = '''\
import time
import json
import hmac
import hashlib
import logging
from typing import Optional

logger = logging.getLogger(__name__)

WEBHOOK_SECRET = "whsec_payment_webhook_2024"
MAX_RETRIES = 5
BASE_DELAY = 1.0


def sign_payload(payload: dict) -> str:
    """Create an HMAC signature for a webhook payload."""
    raw = json.dumps(payload, sort_keys=True)
    return hmac.new(
        WEBHOOK_SECRET.encode(), raw.encode(), hashlib.sha256
    ).hexdigest()


def verify_signature(payload_bytes: bytes, signature: str) -> bool:
    """Verify the HMAC signature of a received webhook."""
    expected = hmac.new(
        WEBHOOK_SECRET.encode(), payload_bytes, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature)


def send_webhook(url: str, event_type: str, payload: dict) -> dict:
    """Send a webhook notification with retry logic."""
    full_payload = {
        "event": event_type,
        "data": payload,
        "timestamp": time.time(),
    }
    signature = sign_payload(full_payload)

    for attempt in range(MAX_RETRIES):
        try:
            result = _deliver(url, full_payload, signature)
            if result["status_code"] in (200, 201, 202):
                logger.info("Webhook delivered to %s on attempt %d", url, attempt + 1)
                return {"status": "delivered", "attempts": attempt + 1}
            logger.warning("Webhook to %s returned %d", url, result["status_code"])
        except Exception as e:
            logger.error("Webhook delivery failed: %s", e)

        delay = BASE_DELAY * (2 ** attempt)
        time.sleep(delay)

    return {"status": "failed", "attempts": MAX_RETRIES}


def build_event_payload(txn: dict, event_type: str) -> dict:
    """Build a webhook event payload from a transaction."""
    return {
        "txn_id": txn.get("txn_id"),
        "user_id": txn.get("user_id"),
        "amount": txn.get("amount"),
        "currency": txn.get("currency"),
        "status": txn.get("status").value if hasattr(txn.get("status"), "value") else str(txn.get("status")),
        "event_type": event_type,
    }


def _deliver(url: str, payload: dict, signature: str) -> dict:
    """Simulate HTTP delivery of a webhook."""
    time.sleep(0.01)
    return {"status_code": 200, "body": "ok"}
'''

_EX_RECONCILER_PY = '''\
import time
import logging
from typing import Optional

logger = logging.getLogger(__name__)


class ReconciliationResult:
    """Holds the result of a reconciliation run."""

    def __init__(self):
        self.matched: list[str] = []
        self.discrepancies: list[dict] = []
        self.missing_from_ledger: list[str] = []
        self.missing_from_provider: list[str] = []
        self.started_at: float = time.time()
        self.completed_at: Optional[float] = None

    def summary(self) -> dict:
        return {
            "matched": len(self.matched),
            "discrepancies": len(self.discrepancies),
            "missing_ledger": len(self.missing_from_ledger),
            "missing_provider": len(self.missing_from_provider),
            "duration": (self.completed_at or time.time()) - self.started_at,
        }


def reconcile(ledger_txns: list[dict], provider_txns: list[dict]) -> ReconciliationResult:
    """Reconcile internal ledger transactions against payment provider records.

    Compares amounts and statuses to find discrepancies.
    """
    result = ReconciliationResult()

    ledger_map = {t["txn_id"]: t for t in ledger_txns if t.get("status") != "refunded"}
    provider_map = {t["txn_id"]: t for t in provider_txns}

    # Check all ledger transactions against provider
    for txn_id, ledger_txn in ledger_map.items():
        provider_txn = provider_map.get(txn_id)
        if provider_txn is None:
            result.missing_from_provider.append(txn_id)
            continue

        if ledger_txn["amount"] == provider_txn["amount"]:
            result.matched.append(txn_id)
        else:
            result.discrepancies.append({
                "txn_id": txn_id,
                "ledger_amount": ledger_txn["amount"],
                "provider_amount": provider_txn["amount"],
                "difference": ledger_txn["amount"] - provider_txn["amount"],
            })

    # Check for transactions in provider but not in ledger
    for txn_id in provider_map:
        if txn_id not in ledger_map:
            result.missing_from_ledger.append(txn_id)

    result.completed_at = time.time()
    return result


def format_discrepancy_report(result: ReconciliationResult) -> str:
    """Format a human-readable reconciliation report."""
    lines = ["=== Reconciliation Report ==="]
    lines.append(f"Matched: {len(result.matched)}")
    lines.append(f"Discrepancies: {len(result.discrepancies)}")
    for d in result.discrepancies:
        lines.append(
            f"  {d['txn_id']}: ledger={d['ledger_amount']}, "
            f"provider={d['provider_amount']}, diff={d['difference']}"
        )
    if result.missing_from_provider:
        lines.append(f"Missing from provider: {len(result.missing_from_provider)}")
    if result.missing_from_ledger:
        lines.append(f"Missing from ledger: {len(result.missing_from_ledger)}")
    return "\\n".join(lines)
'''

_EX_AUDIT_LOG_PY = '''\
import time
import json
import hashlib
import logging
from typing import Optional

logger = logging.getLogger(__name__)

_audit_entries: list[dict] = []


def append_entry(action: str, actor: str, resource_id: str,
                 details: dict = None) -> dict:
    """Append a new entry to the audit log with a hash chain."""
    previous_hash = _audit_entries[-1]["hash"] if _audit_entries else "0" * 32

    entry = {
        "sequence": len(_audit_entries) + 1,
        "timestamp": time.time(),
        "action": action,
        "actor": actor,
        "resource_id": resource_id,
        "details": details or {},
    }

    entry_str = json.dumps(entry, sort_keys=True, default=str)
    entry["hash"] = hashlib.md5(entry_str.encode()).hexdigest()

    _audit_entries.append(entry)
    return entry


def verify_chain() -> dict:
    """Verify the integrity of the audit log hash chain."""
    if not _audit_entries:
        return {"valid": True, "entries_checked": 0}

    for i, entry in enumerate(_audit_entries):
        entry_copy = {k: v for k, v in entry.items() if k != "hash"}
        entry_str = json.dumps(entry_copy, sort_keys=True, default=str)
        expected = hashlib.md5(entry_str.encode()).hexdigest()
        if entry["hash"] != expected:
            return {
                "valid": False,
                "broken_at": i + 1,
                "expected": expected,
                "actual": entry["hash"],
            }

    return {"valid": True, "entries_checked": len(_audit_entries)}


def get_entries(resource_id: str = None, actor: str = None,
                limit: int = 100) -> list[dict]:
    """Query audit log entries with optional filters."""
    results = _audit_entries
    if resource_id:
        results = [e for e in results if e["resource_id"] == resource_id]
    if actor:
        results = [e for e in results if e["actor"] == actor]
    return results[-limit:]


def get_entry_count() -> int:
    """Return total number of audit entries."""
    return len(_audit_entries)


def clear_log() -> None:
    """Clear all audit entries (for testing only)."""
    _audit_entries.clear()
'''

_EX_CURRENCY_PY = '''\
import logging
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

logger = logging.getLogger(__name__)

# Exchange rates relative to USD
EXCHANGE_RATES = {
    "USD": Decimal("1.0"),
    "EUR": Decimal("0.92"),
    "GBP": Decimal("0.79"),
    "JPY": Decimal("149.50"),
    "CAD": Decimal("1.36"),
    "AUD": Decimal("1.53"),
}


def convert(amount: Decimal, from_currency: str, to_currency: str) -> Decimal:
    """Convert an amount between currencies using stored exchange rates."""
    if from_currency == to_currency:
        return amount

    from_rate = EXCHANGE_RATES.get(from_currency)
    to_rate = EXCHANGE_RATES.get(to_currency)

    if from_rate is None:
        raise ValueError(f"Unknown currency: {from_currency}")
    if to_rate is None:
        raise ValueError(f"Unknown currency: {to_currency}")

    # Convert to USD first, then to target currency
    usd_amount = amount / from_rate
    result = usd_amount * to_rate
    return result.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def format_amount(amount: Decimal, currency: str) -> str:
    """Format a monetary amount with currency symbol."""
    symbols = {"USD": "$", "EUR": "\\u20ac", "GBP": "\\u00a3", "JPY": "\\u00a5"}
    symbol = symbols.get(currency, currency + " ")
    if currency == "JPY":
        return f"{symbol}{int(amount)}"
    return f"{symbol}{amount:.2f}"


def validate_amount(amount: float, currency: str) -> bool:
    """Validate that an amount is positive and within reasonable bounds."""
    if amount <= 0:
        return False
    if currency == "JPY" and amount != int(amount):
        return False  # JPY doesn't use decimal places
    if amount > 1_000_000:
        return False  # Sanity cap
    return True
'''

_EX_ENCRYPTION_PY = '''\
import os
import base64
import hashlib
import logging
from typing import Optional

logger = logging.getLogger(__name__)

# In production, this would come from a key management service
_ENCRYPTION_KEY: Optional[bytes] = None


def initialize(key: bytes = None) -> None:
    """Initialize the encryption module with a key."""
    global _ENCRYPTION_KEY
    if key is None:
        _ENCRYPTION_KEY = os.urandom(32)
    else:
        if len(key) != 32:
            raise ValueError("Key must be 32 bytes")
        _ENCRYPTION_KEY = key


def _get_key() -> bytes:
    """Get the current encryption key, initializing if needed."""
    if _ENCRYPTION_KEY is None:
        initialize()
    return _ENCRYPTION_KEY


def encrypt_field(plaintext: str) -> str:
    """Encrypt a string field for storage.

    Uses a simplified XOR-based encryption for demonstration.
    In production, use AES-GCM via a proper crypto library.
    """
    key = _get_key()
    data = plaintext.encode("utf-8")
    key_stream = (key * ((len(data) // len(key)) + 1))[:len(data)]
    encrypted = bytes(a ^ b for a, b in zip(data, key_stream))
    return base64.b64encode(encrypted).decode("ascii")


def decrypt_field(ciphertext: str) -> str:
    """Decrypt a previously encrypted field."""
    key = _get_key()
    encrypted = base64.b64decode(ciphertext)
    key_stream = (key * ((len(encrypted) // len(key)) + 1))[:len(encrypted)]
    decrypted = bytes(a ^ b for a, b in zip(encrypted, key_stream))
    return decrypted.decode("utf-8")


def hash_pii(value: str) -> str:
    """Create a one-way hash of PII for indexing without storing the original."""
    salt = _get_key()[:16]
    return hashlib.sha256(salt + value.encode()).hexdigest()


def mask_card_number(card_number: str) -> str:
    """Mask a card number, showing only the last 4 digits."""
    if len(card_number) < 4:
        return "****"
    return "*" * (len(card_number) - 4) + card_number[-4:]
'''

_EX_EVENT_BUS_PY = '''\
import logging
import threading
from typing import Callable, Any

logger = logging.getLogger(__name__)


class EventBus:
    """Simple pub/sub event dispatcher.

    Supports subscribing to event types and publishing events
    to all registered handlers.
    """

    def __init__(self):
        self._handlers: dict[str, list[Callable]] = {}
        self._lock = threading.Lock()

    def subscribe(self, event_type: str, handler: Callable) -> None:
        """Register a handler for an event type."""
        with self._lock:
            if event_type not in self._handlers:
                self._handlers[event_type] = []
            self._handlers[event_type].append(handler)
            logger.debug("Handler registered for %s", event_type)

    def unsubscribe(self, event_type: str, handler: Callable) -> bool:
        """Remove a handler for an event type. Returns True if found."""
        with self._lock:
            handlers = self._handlers.get(event_type, [])
            if handler in handlers:
                handlers.remove(handler)
                return True
            return False

    def publish(self, event_type: str, data: Any = None) -> int:
        """Publish an event to all registered handlers.

        Returns the number of handlers that were called.
        """
        with self._lock:
            handlers = list(self._handlers.get(event_type, []))

        count = 0
        for handler in handlers:
            try:
                handler(event_type, data)
                count += 1
            except Exception as e:
                logger.error("Handler failed for %s: %s", event_type, e)
        return count

    def clear(self, event_type: str = None) -> None:
        """Clear handlers for a specific event type, or all handlers."""
        with self._lock:
            if event_type:
                self._handlers.pop(event_type, None)
            else:
                self._handlers.clear()

    def list_events(self) -> list[str]:
        """Return all event types with registered handlers."""
        with self._lock:
            return list(self._handlers.keys())
'''

_EX_SCHEMA_SQL = '''\
-- Payment Processing Database Schema
-- Supports transactions, idempotency, webhooks, and audit logging

CREATE TABLE users (
    user_id     VARCHAR(36) PRIMARY KEY,
    email       VARCHAR(255) NOT NULL UNIQUE,
    name        VARCHAR(255) NOT NULL,
    tier        VARCHAR(20) DEFAULT 'free',
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE transactions (
    txn_id           VARCHAR(36) PRIMARY KEY,
    user_id          VARCHAR(36) NOT NULL REFERENCES users(user_id),
    amount           FLOAT NOT NULL,
    currency         VARCHAR(3) NOT NULL DEFAULT 'USD',
    status           VARCHAR(20) NOT NULL DEFAULT 'pending',
    idempotency_key  VARCHAR(64),
    created_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    metadata         JSONB DEFAULT '{}',
    CHECK (amount > 0),
    CHECK (status IN ('pending', 'authorized', 'completed', 'failed', 'refunded'))
);

CREATE INDEX idx_txn_user ON transactions(user_id);
CREATE INDEX idx_txn_status ON transactions(status);
CREATE INDEX idx_txn_created ON transactions(created_at);

CREATE TABLE webhook_deliveries (
    delivery_id  VARCHAR(36) PRIMARY KEY,
    txn_id       VARCHAR(36) NOT NULL REFERENCES transactions(txn_id),
    url          VARCHAR(512) NOT NULL,
    event_type   VARCHAR(50) NOT NULL,
    status       VARCHAR(20) NOT NULL DEFAULT 'pending',
    attempts     INTEGER DEFAULT 0,
    last_attempt TIMESTAMP,
    created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE audit_log (
    id           SERIAL PRIMARY KEY,
    sequence_num INTEGER NOT NULL,
    action       VARCHAR(50) NOT NULL,
    actor        VARCHAR(255) NOT NULL,
    resource_id  VARCHAR(36) NOT NULL,
    details      JSONB DEFAULT '{}',
    hash         VARCHAR(64) NOT NULL,
    created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_audit_resource ON audit_log(resource_id);
CREATE INDEX idx_audit_actor ON audit_log(actor);

-- Idempotency key storage
CREATE TABLE idempotency_keys (
    key_hash     VARCHAR(64) PRIMARY KEY,
    response     JSONB NOT NULL,
    created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    expires_at   TIMESTAMP NOT NULL
);
'''

_EX_TYPES_TS = '''\
/**
 * Type definitions for the payment processing system.
 * These types are used by the frontend and API clients.
 */

export type Currency = "USD" | "EUR" | "GBP" | "JPY" | "CAD" | "AUD";

export type TransactionStatus =
  | "pending"
  | "authorized"
  | "completed"
  | "failed"
  | "refunded";

export type UserTier = "free" | "pro" | "enterprise";

export interface User {
  user_id: string;
  email: string;
  name: string;
  tier: UserTier;
  created_at: string;
}

export interface Transaction {
  txn_id: string;
  user_id: string;
  amount: number;
  currency: Currency;
  status: TransactionStatus;
  idempotency_key?: string;
  created_at: string;
  updated_at: string;
  metadata: Record<string, unknown>;
}

export interface CreateTransactionRequest {
  user_id: string;
  amount: number;
  currency: Currency;
  idempotency_key?: string;
}

export interface RefundRequest {
  txn_id: string;
  refund_amount?: number;
  reason: string;
}

export interface WebhookEvent {
  event: string;
  data: Transaction;
  timestamp: number;
  signature: string;
}

export interface ReconciliationReport {
  matched: number;
  discrepancies: Discrepancy[];
  missing_ledger: string[];
  missing_provider: string[];
  duration: number;
}

export interface Discrepancy {
  txn_id: string;
  ledger_amount: number;
  provider_amount: number;
  difference: number;
}

export interface AuditEntry {
  sequence: number;
  timestamp: number;
  action: string;
  actor: string;
  resource_id: string;
  details: Record<string, unknown>;
  hash: string;
}

export interface PaginatedResponse<T> {
  data: T[];
  total: number;
  page: number;
  per_page: number;
  has_next: boolean;
}
'''


def _make_diff(content, line_count):
    return (
        f'@@ -0,0 +1,{line_count} @@\n'
        + ''.join(f'+{line}\n' for line in content.splitlines())
    )


EXTREME_TASK = {
    "difficulty": "extreme",
    "pr_title": "Add distributed payment processing system",
    "pr_description": (
        "Implements a payment processor with transaction state machine, "
        "idempotency key handling, webhook delivery with HMAC signing, "
        "balance reconciliation, append-only audit logging, currency conversion, "
        "PII encryption, event bus, database schema, and TypeScript type definitions."
    ),
    "max_steps": 40,
    "files": [
        {"filename": "payment_processor.py", "language": "python", "line_count": 120,
         "full_content": _EX_PAYMENT_PROCESSOR_PY, "diff": _make_diff(_EX_PAYMENT_PROCESSOR_PY, 120)},
        {"filename": "idempotency.py", "language": "python", "line_count": 60,
         "full_content": _EX_IDEMPOTENCY_PY, "diff": _make_diff(_EX_IDEMPOTENCY_PY, 60)},
        {"filename": "webhook_sender.py", "language": "python", "line_count": 75,
         "full_content": _EX_WEBHOOK_SENDER_PY, "diff": _make_diff(_EX_WEBHOOK_SENDER_PY, 75)},
        {"filename": "reconciler.py", "language": "python", "line_count": 75,
         "full_content": _EX_RECONCILER_PY, "diff": _make_diff(_EX_RECONCILER_PY, 75)},
        {"filename": "audit_log.py", "language": "python", "line_count": 65,
         "full_content": _EX_AUDIT_LOG_PY, "diff": _make_diff(_EX_AUDIT_LOG_PY, 65)},
        {"filename": "currency.py", "language": "python", "line_count": 55,
         "full_content": _EX_CURRENCY_PY, "diff": _make_diff(_EX_CURRENCY_PY, 55)},
        {"filename": "encryption.py", "language": "python", "line_count": 60,
         "full_content": _EX_ENCRYPTION_PY, "diff": _make_diff(_EX_ENCRYPTION_PY, 60)},
        {"filename": "event_bus.py", "language": "python", "line_count": 60,
         "full_content": _EX_EVENT_BUS_PY, "diff": _make_diff(_EX_EVENT_BUS_PY, 60)},
        {"filename": "schema.sql", "language": "sql", "line_count": 60,
         "full_content": _EX_SCHEMA_SQL, "diff": _make_diff(_EX_SCHEMA_SQL, 60)},
        {"filename": "types.ts", "language": "typescript", "line_count": 90,
         "full_content": _EX_TYPES_TS, "diff": _make_diff(_EX_TYPES_TS, 90)},
    ],
    "prior_comments": [
        {"author": "finance_lead", "body": "Double-check that we can never double-charge a customer."},
        {"author": "security_eng", "body": "Audit log must be tamper-evident. Verify hash chain integrity."},
        {"author": "platform_eng", "body": "Webhook signatures must match between sender and receiver."},
        {"author": "dba", "body": "Make sure monetary columns use appropriate precision.", "file": "schema.sql", "line": 18},
        {"author": "reviewer5", "body": "Currency conversion and encryption modules look solid."},
    ],
    "ground_truth": [
        {
            "file": "payment_processor.py", "line": 69, "severity": "critical",
            "category": "race_condition",
            "fix": "Use a lock or DB transaction to ensure pending->authorized->completed is atomic",
            "difficulty": 0.8,
            "description": "process_payment is not atomic — concurrent calls can double-charge by both transitioning pending->authorized",
        },
        {
            "file": "idempotency.py", "line": 50, "severity": "high",
            "category": "security",
            "fix": "Use hmac.compare_digest(provided_key, stored_key) for constant-time comparison",
            "difficulty": 0.7,
            "description": "compare_keys uses == for string comparison — timing attack can leak valid idempotency keys",
        },
        {
            "file": "idempotency.py", "line": 19, "severity": "medium",
            "category": "logic",
            "fix": "Also delete the stored response when the key expires, or return None and clean up",
            "difficulty": 0.6,
            "description": "check_idempotency returns None for expired keys but doesn't delete the entry — stale responses accumulate",
        },
        {
            "file": "webhook_sender.py", "line": 17, "severity": "high",
            "category": "cross_file",
            "fix": "sign_payload should sign the raw bytes that verify_signature will receive, or both should use the same serialization",
            "difficulty": 0.8,
            "description": "sign_payload signs json.dumps(payload) but verify_signature receives raw bytes — signatures will never match if caller serializes differently",
        },
        {
            "file": "webhook_sender.py", "line": 50, "severity": "medium",
            "category": "edge_case",
            "fix": "Use delay = BASE_DELAY * (2 ** (attempt + 1)) to ensure meaningful backoff from the first retry",
            "difficulty": 0.5,
            "description": "Retry delay 2**0=1s on first attempt — no actual backoff, first retry fires immediately at base delay",
        },
        {
            "file": "reconciler.py", "line": 46, "severity": "high",
            "category": "logic",
            "fix": "Compare using Decimal: abs(Decimal(str(a)) - Decimal(str(b))) < Decimal('0.01')",
            "difficulty": 0.7,
            "description": "Reconciler compares monetary amounts with == on floats — floating point rounding causes false discrepancies",
        },
        {
            "file": "reconciler.py", "line": 36, "severity": "high",
            "category": "logic",
            "fix": "Remove the status != 'refunded' filter, or handle refunds separately",
            "difficulty": 0.65,
            "description": "reconcile() skips refunded transactions from ledger — refunds in provider will show as missing from ledger",
        },
        {
            "file": "audit_log.py", "line": 27, "severity": "high",
            "category": "security",
            "fix": "Use hashlib.sha256 instead of md5, and include previous_hash in the entry before hashing",
            "difficulty": 0.75,
            "description": "Audit log hash chain uses MD5 (weak) and doesn't include previous_hash — chain provides no tamper evidence",
        },
        {
            "file": "audit_log.py", "line": 12, "severity": "medium",
            "category": "race_condition",
            "fix": "Use a threading.Lock around the read-of-previous-hash and append operations",
            "difficulty": 0.6,
            "description": "Concurrent append_entry calls can interleave, causing two entries to share the same previous_hash and breaking the chain",
        },
        {
            "file": "schema.sql", "line": 16, "severity": "high",
            "category": "financial",
            "fix": "Use DECIMAL(10,2) instead of FLOAT for the amount column",
            "difficulty": 0.6,
            "description": "amount column uses FLOAT — floating point precision loss on monetary values (e.g., 0.1 + 0.2 != 0.3)",
        },
        {
            "file": "schema.sql", "line": 19, "severity": "high",
            "category": "data_integrity",
            "fix": "Add UNIQUE constraint: idempotency_key VARCHAR(64) UNIQUE",
            "difficulty": 0.65,
            "description": "idempotency_key column has no UNIQUE constraint — duplicate payments can be inserted at the DB level",
        },
        {
            "file": "types.ts", "line": 46, "severity": "medium",
            "category": "type_safety",
            "fix": "Make refund_amount required (remove ?) since processor assumes it's present for refunds",
            "difficulty": 0.55,
            "description": "RefundRequest.refund_amount is optional (?) but payment_processor.process_refund uses it without None check",
        },
        {
            "file": "payment_processor.py", "line": 81, "severity": "high",
            "category": "error_handling",
            "fix": "Transition to FAILED via transition_status() instead of direct assignment, and rollback the authorization",
            "difficulty": 0.7,
            "description": "process_payment catches Exception and sets status=FAILED directly, bypassing state machine validation and not rolling back the authorization side effect",
        },
    ],
}
