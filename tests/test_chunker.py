"""Token windowing and text cleanup in the PDF chunker (no PDFs needed)."""
from src.rag.chunker import CHUNK_SIZE, OVERLAP, STRIDE, _clean, _window


def test_stride_is_chunk_minus_overlap():
    assert STRIDE == CHUNK_SIZE - OVERLAP > 0


def test_empty_input_gives_no_windows():
    assert _window([]) == []


def test_short_input_is_one_window():
    tokens = list(range(10))
    assert _window(tokens) == [tokens]


def test_windows_overlap_and_cover_every_token():
    tokens = list(range(1234))
    windows = _window(tokens)
    assert all(len(w) <= CHUNK_SIZE for w in windows)
    for prev, nxt in zip(windows, windows[1:]):
        assert prev[-OVERLAP:] == nxt[:OVERLAP]  # consecutive chunks share OVERLAP tokens
    assert windows[0][0] == 0 and windows[-1][-1] == tokens[-1]
    assert set(t for w in windows for t in w) == set(tokens)


def test_clean_collapses_whitespace():
    assert _clean("  Attention\n\nis   all\tyou\r\nneed  ") == "Attention is all you need"
    assert _clean("\n \t") == ""
