from app.agent import ASCII, CITE_RE


def test_model_bracket_variants_are_cited():
    text = "declined 【TXN‑1001】 see 【DOC‑holds‑3】"
    assert CITE_RE.findall(text.translate(ASCII)) == ["TXN-1001", "DOC-holds-3"]
