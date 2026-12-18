import logging

import pytest

from app.redact import Redactor, StreamRestorer, install_log_filter

CARD = "4111 1111 1111 1111"
SSN = "123-45-6789"
EMAIL = "jane.doe+x@example.co.uk"
IBAN = "GB82 WEST 1234 5698 7654 32"


@pytest.mark.parametrize(
    "text,expected",
    [
        (f"card {CARD}.", "card <CARD_1>."),
        ("card 4111-1111-1111-1111 12/27", "card <CARD_1> 12/27"),
        ("amex 378282246310005", "amex <CARD_1>"),
        (f"card {CARD} 12 times", "card <CARD_1> 12 times"),
        (f"ssn {SSN}", "ssn <SSN_1>"),
        ("SSN: 123456789", "SSN: <SSN_1>"),
        (f"mail {EMAIL}.", "mail <EMAIL_1>."),
        ("account number 000123456789", "account number <ACCOUNT_1>"),
        ('{"account_number": "12345678"}', '{"account_number": "<ACCOUNT_1>"}'),
        ("acct #12345678", "acct #<ACCOUNT_1>"),
        (f"pay {IBAN} now", "pay <ACCOUNT_1> now"),
    ],
)
def test_redacts(text, expected):
    r = Redactor()
    assert r.redact(text) == expected
    assert r.restore(expected) == text


@pytest.mark.parametrize(
    "text",
    [
        "TXN-1001 DOC-12 CUS-201",
        "3f2b8c1a-9d4e-4f6a-8b2c-1a2b3c4d5e6f",
        "41111111-1111-4111-8111-111111111111",
        "amount_cents 489900, $1,250.00, 4111111111.111111",
        "2026-12-01 09:12:00+00 and 2026-12-01T09:12:00.123456Z",
        "epoch_ms 1797000000006",
        "not luhn 4111111111111112",
        "account history shows 3 holds",
    ],
)
def test_leaves_alone(text):
    assert Redactor().redact(text) == text


def test_stable_numbering():
    r = Redactor()
    out = r.redact(f"{CARD}, 5555555555554444, 4111111111111111")
    assert out == "<CARD_1>, <CARD_2>, <CARD_1>"
    assert r.restore("<CARD_1> <CARD_9>") == f"{CARD} <CARD_9>"


def test_obj_roundtrip():
    r = Redactor()
    obj = {"email": EMAIL, "rows": [{"account_number": 12345678, "amount_cents": 489900}], "n": None, "ok": True}
    out = r.redact_obj(obj)
    assert out == {"email": "<EMAIL_1>", "rows": [{"account_number": "<ACCOUNT_1>", "amount_cents": 489900}], "n": None, "ok": True}
    assert r.restore_obj(out)["email"] == EMAIL
    assert obj["email"] == EMAIL  # input untouched
    assert r.redact_obj((4111111111111111,)) == ["<CARD_1>"]


@pytest.mark.parametrize("size", [1, 2, 3, 5, 100])
def test_stream_split_placeholders(size):
    r = Redactor()
    red = r.redact(f"a < b, {CARD} and {EMAIL} <b> <CAR")
    s = StreamRestorer(r)
    out = "".join(s.feed(red[i : i + size]) for i in range(0, len(red), size)) + s.flush()
    assert out == f"a < b, {CARD} and {EMAIL} <b> <CAR"


def test_stream_does_not_hold_plain_text():
    r = Redactor()
    r.redact(CARD)
    s = StreamRestorer(r)
    assert s.feed("x < y") == "x < y"
    assert s.feed(" <CA") == " "
    assert s.feed("RD_1>!") == f"{CARD}!"
    assert s.flush() == ""


def test_log_filter(caplog):
    install_log_filter()
    install_log_filter()  # idempotent
    caplog.set_level(logging.INFO)
    log = logging.getLogger("uvicorn.error")
    log.info("user %s paid with %s", EMAIL, CARD)
    log.info("account %s", 12345678)
    log.info({"ssn": SSN})
    try:
        raise ValueError(f"bad {SSN}")
    except ValueError:
        logging.getLogger("some.child").exception("boom")
    for secret in (EMAIL, CARD, SSN, "12345678"):
        assert secret not in caplog.text
    assert "<EMAIL_1>" in caplog.text


def test_log_filter_keeps_uvicorn_access_args():
    install_log_filter()
    args = ("1.2.3.4:5", "GET", f"/x?email={EMAIL}", "1.1", 200)
    rec = logging.getLogger("uvicorn.access").makeRecord(
        "uvicorn.access", 20, "f", 1, '%s - "%s %s HTTP/%s" %d', args, None
    )
    assert len(rec.args) == 5 and rec.args[4] == 200
    assert EMAIL not in rec.getMessage()
