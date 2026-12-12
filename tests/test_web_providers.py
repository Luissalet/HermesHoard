from unittest.mock import Mock

import pytest

from tantalus_hoard.search import WebSearch


def provider(engine, url):
    return Mock(return_value=([dict(engine=engine, url=url, title=engine, rank=1)], ""))


def searcher():
    search = WebSearch(None, searxng_url="http://localhost:8080")
    search._searxng = provider("searxng", "https://example.com/primary")
    search._ddg = Mock(return_value=([], "blocked"))
    search._bing = provider("bing", "https://example.com/secondary")
    return search


def test_configured_results_skip_html_engines_and_their_errors():
    search = searcher()
    hits, errors = search.search("camera", 3, freshness_days=2)
    assert [h.engine for h in hits] == ["searxng"] and not errors
    search._searxng.assert_called_once_with("camera", 3, 2)
    search._ddg.assert_not_called()
    search._bing.assert_not_called()


@pytest.mark.parametrize("failure", ["empty", "unsafe", "timeout"])
def test_no_usable_result_tries_both_fallbacks_and_retains_diagnostics(failure):
    search = searcher()
    if failure == "empty":
        search._searxng.return_value = ([], "no results")
    elif failure == "unsafe":
        search._searxng = provider("searxng", "http://127.0.0.1/local")
    else:
        search._searxng.side_effect = TimeoutError()
    hits, errors = search.search("camera", 2, freshness_days=3)
    assert [h.engine for h in hits] == ["bing"]
    search._bing.assert_called_once_with("camera", 2, 3)
    assert errors["ddg"] == "blocked"
    assert ("searxng" in errors) == (failure != "unsafe")


def test_explicit_engines_and_news_never_trigger_fallback():
    search = searcher()
    search._gnews = search._bingnews = Mock(return_value=([], "empty"))
    assert not search.search("camera", engines=["ddg"])[0]
    assert not search.search("camera", news=True)[0]
    search._ddg.assert_called_once()
    search._bing.assert_not_called()
    search._searxng.assert_not_called()
    assert search._gnews.call_count == 2


def test_configured_providers_merge_and_runtime_changes_take_effect():
    search = searcher()
    search.brave_key = "configured"
    search._brave = provider("brave", "https://example.com/other")
    assert {h.engine for h in search.search("camera")[0]} == {"searxng", "brave"}
    search.searxng_url = ""
    assert [h.engine for h in search.search("camera")[0]] == ["brave"]
    search.brave_key = ""
    assert [h.engine for h in search.search("camera")[0]] == ["bing"]
