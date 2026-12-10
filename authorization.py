"""One-time code authorization for domains outside the allowed list.

How it works:
  1. The model asks for an unknown domain with browser_request_site.
  2. This module generates a 6 digit code and sends it to the user over Telegram
     (or, if Telegram is not configured or fails, in a Windows message box).
     The code is NEVER returned to the model, so it cannot authorize itself.
  3. The user types the code in the chat and the model calls browser_authorize_site.
  4. If it matches, the domain (and its subdomains) is allowed for a limited time.

Fixed rules:
  * Codes expire after 5 minutes and allow 3 attempts.
  * Only a salted hash of the code is kept, never the code itself.
  * Domains in blocked_domains (banks, payments, identity providers) can never be authorized.
  * Every request, success and failure is appended to an audit log (no codes in it).
"""

import hashlib
import hmac
import json
import os
import secrets
import threading
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

CODE_TTL_S = 5 * 60
MAX_ATTEMPTS = 3
DEFAULT_MINUTES = 120
MAX_MINUTES = 8 * 60


def domain_of(url_or_domain: str) -> str:
    """Lowercase host without port or www., from a URL or a bare domain."""
    text = url_or_domain.strip().lower()
    if "://" not in text:
        text = "https://" + text
    host = urllib.parse.urlparse(text).netloc.split("@")[-1].split(":")[0]
    return host[4:] if host.startswith("www.") else host


def matches(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain)


def _hash(code: str, salt: str) -> str:
    return hashlib.sha256((salt + code).encode()).hexdigest()


@dataclass
class _Request:
    domain: str
    reason: str
    salt: str
    code_hash: str
    expires: float
    attempts: int = 0


@dataclass
class Authorizer:
    """Keeps pending requests and temporarily authorized domains in memory."""

    blocked: list = field(default_factory=list)
    log_path: Path | None = None
    send: object = None  # callable (text) -> bool, for tests or other channels
    clock: object = time.time
    _pending: dict = field(default_factory=dict)
    _granted: dict = field(default_factory=dict)  # domain -> expiry (epoch)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def is_blocked(self, host: str) -> bool:
        return any(matches(host, d) for d in self.blocked)

    def is_granted(self, host: str) -> bool:
        now = self.clock()
        with self._lock:
            self._granted = {d: t for d, t in self._granted.items() if t > now}
            return any(matches(host, d) for d in self._granted)

    def active(self) -> dict:
        now = self.clock()
        return {d: int((t - now) // 60) for d, t in self._granted.items() if t > now}

    def request(self, url: str, reason: str) -> str:
        """Generate and deliver a code. The returned message never contains it."""
        domain = domain_of(url)
        if not domain or "." not in domain:
            raise ValueError("Invalid domain.")
        if self.is_blocked(domain):
            raise ValueError(f"{domain} is in blocked_domains and cannot be authorized, not even with a code.")
        code = f"{secrets.randbelow(10**6):06d}"
        salt = secrets.token_hex(8)
        with self._lock:
            self._pending[domain] = _Request(
                domain, reason[:200], salt, _hash(code, salt), self.clock() + CODE_TTL_S
            )
        text = (
            f"🔐 Claude asks to open: {domain}\nReason: {reason[:200]}\n\n"
            f"Code: {code}\n(expires in 5 min). If you did not ask for this, ignore it."
        )
        delivered = (self.send or deliver)(text)
        self._log("request", domain, reason)
        if not delivered:
            with self._lock:
                self._pending.pop(domain, None)
            raise RuntimeError("Could not deliver the code (no Telegram, no message box). Nothing was authorized.")
        return (
            f"A code for {domain} was sent to the user. Ask them to type it in the chat, then call "
            f"browser_authorize_site. It expires in 5 minutes."
        )

    def authorize(self, domain: str, code: str, minutes: int = DEFAULT_MINUTES) -> str:
        domain = domain_of(domain)
        now = self.clock()
        with self._lock:
            req = self._pending.get(domain)
            if req is None:
                raise ValueError(f"No pending request for {domain}. Call browser_request_site first.")
            if now > req.expires:
                self._pending.pop(domain)
                raise ValueError("The code expired. Request a new one.")
            req.attempts += 1
            if not hmac.compare_digest(req.code_hash, _hash(code.strip(), req.salt)):
                if req.attempts >= MAX_ATTEMPTS:
                    self._pending.pop(domain)
                    self._log("locked_out", domain, "")
                    raise ValueError("Wrong code 3 times, request cancelled.")
                self._log("wrong_code", domain, "")
                raise ValueError(f"Wrong code ({req.attempts}/{MAX_ATTEMPTS}).")
            self._pending.pop(domain)
            mins = max(1, min(int(minutes), MAX_MINUTES))
            self._granted[domain] = now + mins * 60
        self._log("granted", domain, f"{mins} min")
        return f"{domain} authorized for {mins} minutes (subdomains included)."

    def revoke(self, domain: str = "") -> str:
        with self._lock:
            if domain:
                self._granted.pop(domain_of(domain), None)
            else:
                self._granted.clear()
        self._log("revoked", domain or "(all)", "")
        return "Authorization revoked."

    def _log(self, event: str, domain: str, detail: str):
        if not self.log_path:
            return
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps({"t": time.strftime("%Y-%m-%d %H:%M:%S"), "event": event,
                           "domain": domain, "detail": detail}, ensure_ascii=False)
        with self.log_path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")


# ---------------------------------------------------------------------------
# Out of band delivery: the code goes to the user, never to the model
# ---------------------------------------------------------------------------

ENV_PATH = Path(__file__).resolve().parent / ".env"


def _read_env(path: Path) -> dict:
    values = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                values[k.strip()] = v.strip().strip('"').strip("'")
    return values


def _telegram(text: str) -> bool:
    env = {**_read_env(ENV_PATH), **os.environ}
    token, chat = env.get("TELEGRAM_BOT_TOKEN"), env.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        return False
    data = urllib.parse.urlencode({"chat_id": chat, "text": text}).encode()
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage",
                                    data=data, timeout=10) as r:
            return r.status == 200
    except Exception:
        return False


def _message_box(text: str) -> bool:
    """Windows message box in a background thread, so the server is not blocked."""
    try:
        import ctypes
        box = ctypes.windll.user32.MessageBoxW  # Windows only
    except Exception:
        return False
    threading.Thread(target=box, args=(None, text, "Brave Connector", 0x40040), daemon=True).start()
    return True


def deliver(text: str) -> bool:
    return _telegram(text) or _message_box(text)
