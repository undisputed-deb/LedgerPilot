"""PII redaction: reversible placeholders, stream restore, log scrubbing."""

import logging
import re

_END = r"(?![\w-]|\.\d)"
_CARD = re.compile(
    r"(?<![\w.-])(?=[2-6])(?:"  # card networks start 2-6; keeps epoch millis out
    r"\d{13,19}"
    r"|\d{4}([ -])\d{4}\1\d{4}\1(?:\d{4}\1\d{3}|\d{1,4})"
    r"|\d{4}([ -])\d{6}\2\d{4,5}"
    r")" + _END
)
_SSN = re.compile(r"(?<![\w.-])\d{3}([ -])\d{2}\1\d{4}" + _END)
_SSN_BARE = re.compile(r"(?i)(\bssn\b[\"']?\s*(?:is\s+|[:=#]\s*)?[\"']?)(\d{9})" + _END)
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,3})?\b")
# A bare digit run is only an account number when the text says so.
_ACCOUNT = re.compile(
    r"(?i)(\b(?:account|acct|a/c)(?:[ _-]?(?:number|num|no|id))?\.?[\"']?\s*(?:is\s+)?[:=#]?\s*[\"']?)"
    r"(\d{6,17})" + _END
)
_ACCOUNT_KEY = re.compile(r"(?i)(account|acct)[ _-]?(number|num|no|id)?|iban")
_PLACEHOLDER = re.compile(r"<(?:CARD|SSN|EMAIL|ACCOUNT)_\d+>")


def _luhn(value: str) -> bool:
    digits = [int(c) for c in value if c.isdigit()][::-1]
    return sum(d if i % 2 == 0 else (d * 2 - 9 if d > 4 else d * 2) for i, d in enumerate(digits)) % 10 == 0


def _iban_ok(value: str) -> bool:
    s = value.replace(" ", "")
    return int("".join(str(int(c, 36)) for c in s[4:] + s[:4])) % 97 == 1


class Redactor:
    """One instance per request: same value -> same placeholder."""

    def __init__(self) -> None:
        self._by_value: dict[tuple[str, str], str] = {}
        self.originals: dict[str, str] = {}

    def _sub(self, kind: str, raw: str) -> str:
        key = (kind, re.sub(r"[ -]", "", raw).lower())
        if key not in self._by_value:
            n = sum(k == kind for k, _ in self._by_value) + 1
            self._by_value[key] = f"<{kind}_{n}>"
            self.originals[self._by_value[key]] = raw
        return self._by_value[key]

    def redact(self, text: str) -> str:
        text = _EMAIL.sub(lambda m: self._sub("EMAIL", m[0]), text)
        text = _IBAN.sub(lambda m: self._sub("ACCOUNT", m[0]) if _iban_ok(m[0]) else m[0], text)
        text = _ACCOUNT.sub(lambda m: m[1] + self._sub("ACCOUNT", m[2]), text)
        text = _SSN_BARE.sub(lambda m: m[1] + self._sub("SSN", m[2]), text)
        text = _SSN.sub(lambda m: self._sub("SSN", m[0]), text)
        return _CARD.sub(lambda m: self._sub("CARD", m[0]) if _luhn(m[0]) else m[0], text)

    def redact_obj(self, obj):
        if isinstance(obj, str):
            return self.redact(obj)
        if isinstance(obj, dict):
            return {
                self.redact_obj(k): self._sub("ACCOUNT", str(v))
                if _ACCOUNT_KEY.fullmatch(str(k)) and type(v) in (str, int) and re.search(r"\d{6}", str(v))
                else self.redact_obj(v)
                for k, v in obj.items()
            }
        if isinstance(obj, (list, tuple)):
            return [self.redact_obj(v) for v in obj]
        if type(obj) is int:
            red = self.redact(str(obj))
            return obj if red == str(obj) else red
        return obj

    def restore(self, text: str) -> str:
        return _PLACEHOLDER.sub(lambda m: self.originals.get(m[0], m[0]), text)

    def restore_obj(self, obj):
        if isinstance(obj, str):
            return self.restore(obj)
        if isinstance(obj, dict):
            return {self.restore_obj(k): self.restore_obj(v) for k, v in obj.items()}
        if isinstance(obj, (list, tuple)):
            return [self.restore_obj(v) for v in obj]
        return obj


class StreamRestorer:
    """Restore placeholders in a token stream; they may split across chunks."""

    def __init__(self, redactor: Redactor) -> None:
        self._redactor = redactor
        self._buf = ""

    def feed(self, chunk: str) -> str:
        self._buf += chunk
        cut = self._buf.rfind("<")
        tail = self._buf[cut:] if cut >= 0 else ""
        if not (tail and any(p != tail and p.startswith(tail) for p in self._redactor.originals)):
            cut = len(self._buf)
        ready, self._buf = self._buf[:cut], self._buf[cut:]
        return self._redactor.restore(ready)

    def flush(self) -> str:
        ready, self._buf = self._buf, ""
        return self._redactor.restore(ready)


def _scrub(record: logging.LogRecord) -> None:
    r = Redactor()

    def clean(value):
        if isinstance(value, (bool, float)) or value is None:
            return value
        if isinstance(value, (str, int, dict, list, tuple)):
            return r.redact_obj(value)
        red = r.redact(str(value))
        return value if red == str(value) else red

    record.msg = clean(record.msg)
    if isinstance(record.args, dict):
        record.args = r.redact_obj(record.args)
    elif record.args:
        record.args = tuple(clean(a) for a in record.args)
    # context split between format string and args, e.g. "account %s"
    # uvicorn.access formatter unpacks args, so they must survive there
    if record.args and record.name != "uvicorn.access":
        full = record.getMessage()
        red = r.redact(full)
        if red != full:
            record.msg, record.args = red, ()
    if record.exc_info:
        record.exc_text = r.redact(logging.Formatter().formatException(record.exc_info))
    if record.stack_info:
        record.stack_info = r.redact(record.stack_info)


def install_log_filter() -> None:
    """Scrub at record creation: covers root, uvicorn, child loggers and later-added handlers.

    (A logging.Filter on the root logger is skipped for records from child loggers.)
    ponytail: `extra=` fields are not scrubbed; none are used.
    """
    previous = logging.getLogRecordFactory()
    if getattr(previous, "_redacting", False):
        return

    def factory(*args, **kwargs):
        record = previous(*args, **kwargs)
        try:
            _scrub(record)
        except Exception:  # noqa: BLE001 - bad format args: drop content rather than leak it
            record.msg, record.args, record.exc_info = "[unloggable record redacted]", (), None
        return record

    factory._redacting = True
    logging.setLogRecordFactory(factory)
