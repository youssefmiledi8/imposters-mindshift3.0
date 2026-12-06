from app.services.cleaning_service import clean_prompt, protect_spans, restore_spans


def test_collapses_whitespace_and_blank_lines():
    r = clean_prompt("Summarize   this\t\ttext.\n\n\n\n\nThen   stop.   ", remove_fillers=False)
    assert r.cleaned == "Summarize this text.\n\nThen stop."
    assert r.operations["blank_lines_collapsed"] == 1


def test_normalizes_line_breaks():
    assert clean_prompt("a line\r\nanother line\rthird", remove_fillers=False).cleaned == \
        "a line\nanother line\nthird"


def test_removes_duplicate_paragraphs_lines_sentences_and_words():
    para = "Explain the difference between TCP and UDP for a beginner audience."
    text = f"{para}\n\n{para}\n\nUse an analogy. Use an analogy. Keep it short short."
    r = clean_prompt(text, remove_fillers=False)
    assert r.cleaned.count(para) == 1
    assert r.cleaned.count("Use an analogy.") == 1
    assert "short short" not in r.cleaned
    assert r.operations["duplicate_blocks_removed"] == 1


def test_keeps_grammatical_repeats():
    r = clean_prompt("He said that that approach had had issues.", remove_fillers=False)
    assert "that that" in r.cleaned and "had had" in r.cleaned


def test_normalizes_repeated_punctuation_but_keeps_ellipsis():
    r = clean_prompt("Why does this fail???? It is urgent!!! Wait......", remove_fillers=False)
    assert r.cleaned == "Why does this fail? It is urgent! Wait..."


def test_preserves_negations_numbers_and_constraints_when_removing_fillers():
    text = "Hello! Could you please list 5 cities but do not include Paris. You must never exceed 50 words."
    r = clean_prompt(text)
    for keep in ("5", "do not", "Paris", "must never", "50 words"):
        assert keep in r.cleaned
    assert not r.cleaned.lower().startswith("hello")
    assert r.operations["filler_expressions_removed"] >= 2
    assert r.cleaned.startswith("List 5 cities")


def test_keeps_just_because_it_means_only():
    assert "just the JSON" in clean_prompt("Return just the JSON.").cleaned


def test_code_blocks_inline_code_and_urls_are_untouched():
    code = "```python\ndef f(x):\n    return  x  *  2   # keep   spacing\n\n\n\n```"
    text = f"Fix   this:\n{code}\nSee https://example.com/a__b??c=1 and `a  =  b`!!!"
    r = clean_prompt(text)
    assert code in r.cleaned
    assert "https://example.com/a__b??c=1" in r.cleaned
    assert "`a  =  b`" in r.cleaned
    assert r.protected_spans == 3


def test_protect_restore_roundtrip():
    text = "run `ls -la` then visit http://x.io/?q=1"
    masked, spans = protect_spans(text)
    assert "ls -la" not in masked
    assert restore_spans(masked, spans) == text


def test_reports_operations_and_lengths():
    r = clean_prompt("a  b")
    d = r.as_dict()
    assert d["chars_before"] == 4 and d["chars_after"] == 3
    assert "whitespace_runs_collapsed" in d["operations"]


def test_filler_followed_by_comma_is_removed():
    assert clean_prompt("Basically, the tone should be formal.").cleaned == "The tone should be formal."
