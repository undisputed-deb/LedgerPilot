from functools import lru_cache


@lru_cache(maxsize=1)
def _model():
    from fastembed import TextEmbedding

    return TextEmbedding("BAAI/bge-small-en-v1.5")


def embed(text: str) -> list[float]:
    return [float(x) for x in next(iter(_model().embed([text])))]
