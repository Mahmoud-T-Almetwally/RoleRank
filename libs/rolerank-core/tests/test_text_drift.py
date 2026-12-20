from rolerank_core.drift import psi
from rolerank_core.text import term_freq, tokenize


def test_tokenize_basic():
    toks = tokenize("Senior Backend Engineer — Python & SQL (remote)")
    assert "senior" in toks and "python" in toks and "sql" in toks
    assert "&" not in toks and "the" not in toks
    assert "backend" in toks and "remote" in toks


def test_tokenize_keeps_compound_tokens():
    toks = tokenize("C++ and Node.js and CI/CD")
    assert "c++" in toks and "node.js" in toks
    assert "ci/cd" not in toks  # slash not in token charset; "ci" and "cd" separately
    assert "ci" in toks or "cd" in toks


def test_term_freq_counts():
    tf = term_freq(tokenize("python python python rust"))
    assert tf == {"python": 3, "rust": 1}


def test_psi_identical_is_zero():
    a = {"python": 50, "sql": 30, "docker": 20}
    assert psi(a, a) == 0.0


def test_psi_shifted_is_positive_and_larger():
    base = {"python": 50, "sql": 30, "docker": 20}
    mild = {"python": 45, "sql": 32, "docker": 23}
    wild = {"python": 90, "sql": 8, "docker": 2}
    assert 0.0 <= psi(base, mild) < psi(base, wild)
    assert psi(base, wild) > 0.2  # significant shift flagged


def test_psi_handles_disjoint_vocab():
    psi({"a": 10}, {"b": 10})  # must not raise; smoothed
