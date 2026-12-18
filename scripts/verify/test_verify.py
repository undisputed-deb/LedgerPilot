"""Offline tests for the helpers in verify.py. No network, no DB, no docker."""
import verify


def test_parse_sse():
    raw = 'event: token\ndata: {"text":"a"}\n\nevent: done\ndata: {}\n\n'
    assert verify.parse_sse(raw) == [("token", {"text": "a"}), ("done", {})]


def test_load_env(tmp_path):
    p = tmp_path / ".env"
    p.write_text("# c\nA=1\nB='two'\nC=\"x=y\"\n\n")
    assert verify.load_env(p) == {"A": "1", "B": "two", "C": "x=y"}


def test_scrub_masks_secrets_only():
    env = {"API_KEY": "s3cretvalue", "GROQ_MODEL": "openai/gpt-oss-120b"}
    assert verify.scrub("s3cretvalue openai/gpt-oss-120b", env) == "*** openai/gpt-oss-120b"


def test_table_reports_pass_and_fail():
    out = verify.table([("a", True, "ok"), ("b", False, "no | pipe\nnewline")])
    assert "| a | PASS | ok |" in out
    assert "| b | FAIL | no / pipe newline |" in out
