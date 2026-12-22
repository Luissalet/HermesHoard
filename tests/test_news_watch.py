"""A watcher of news keeps finding when its news engines close the door, without pouring everything out the first time."""
from tantalus_hoard.info import InfoSentry
from tantalus_hoard.model import SearchHit


class Search:
    """``engines`` given: the news. None: the search of the app."""

    def __init__(self, news, own=()):
        self.news, self.own, self.asked = news, list(own), []

    def search(self, query, limit=10, *, freshness_days=None, engines=None, news=False):
        self.asked.append(engines)
        if engines:
            return self.news
        return [SearchHit(url=u, title=u, snippet="Pokemon en Costco", engine="searxng", rank=i) for i, u in enumerate(self.own, 1)], {}


BLOCKED = ([], {"gnews": "blocked: robots", "bingnews": "no results"})


def look(search, row):
    found, update = InfoSentry(None, search).check_source({"kind": "search", "value": "costco pokemon", **row}, {})
    return [f.url for f in found], {**row, **update}


def test_the_own_search_answers_for_a_closed_news_engine_and_only_new_pages_are_told():
    search = Search(BLOCKED, ["https://a.example/1", "https://b.example/2"])
    known = {"last_hash": "search:0123", "last_text": "a.example/old"}
    told, row = look(search, known)
    assert told == [] and row["last_error"] == "" and search.asked == [["gnews", "bingnews", "bing"], None]
    search.own.append("https://c.example/3")
    told, row = look(search, row)
    assert told == ["https://c.example/3"]
    assert look(search, row)[0] == []


def test_a_new_watcher_still_tells_what_it_finds_the_first_time():
    assert look(Search(BLOCKED, ["https://a.example/1"]), {})[0] == ["https://a.example/1"]


def test_a_quiet_week_is_not_a_closed_door():
    search = Search(([], {"gnews": "no results", "bingnews": "no results"}), ["https://a.example/1"])
    told, row = look(search, {"last_hash": "search:0123"})
    assert told == [] and len(search.asked) == 1 and "no results" in row["last_error"]


def test_the_news_come_back_when_the_engine_opens_again():
    search = Search(BLOCKED, ["https://a.example/1"])
    row = look(search, {"last_hash": "search:0123"})[1]
    search.news = ([SearchHit(url="https://news.example/9", title="n", snippet="", engine="gnews", rank=1)], {})
    told, row = look(search, row)
    assert told == ["https://news.example/9"] and row["last_hash"].startswith("search:")
