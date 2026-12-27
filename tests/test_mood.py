import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from doom import mood

NOW = datetime(2026, 12, 27, 12, tzinfo=timezone.utc)


def rss(*items):
    return ('<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>x</title>'
            + "".join(items) + "</channel></rss>")


def item(title="Bleak", link="https://example.com/a", when="Sun, 27 Dec 2026 09:00:00 GMT",
         description="<![CDATA[<p>Boos &amp; <b>jeers</b></p><p>Again</p>]]>"):
    return (f"<item><title>{title}</title><link>{link}</link><pubDate>{when}</pubDate>"
            f"<description>{description}</description></item>")


ATOM = """<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><title>Blog</title><entry>
<title type="html"><![CDATA[Spiraling &#8211; again]]></title>
<link rel="self" href="https://example.com/self"/>
<link rel="alternate" href="https://example.com/post"/>
<updated>2026-12-27T01:00:00-05:00</updated><published>2026-12-26T17:18:42-05:00</published>
<summary type="html"><![CDATA[<p>Rudderless</p>]]></summary></entry></feed>"""


@pytest.fixture
def serve(monkeypatch):
    def install(pages):
        def fetch(url):
            page = pages[url]
            if isinstance(page, Exception):
                raise page
            return page
        monkeypatch.setattr(mood.data, "fetch_text", fetch)
        return mood.read_feeds(pages, NOW)
    return install


def test_reads_rss_and_strips_html(serve):
    assert serve({"https://feed.example/rss": rss(item())}) == [{
        "title": "Bleak", "summary": "Boos & jeers Again", "url": "https://example.com/a",
        "source": "feed.example", "published": "2026-12-27T09:00:00+00:00"}]


def test_reads_atom(serve):
    assert serve({list(mood.FEEDS)[3]: ATOM}) == [{
        "title": "Spiraling \u2013 again", "summary": "Rudderless",
        "url": "https://example.com/post", "source": "Royal Blue Mersey",
        "published": "2026-12-26T22:18:42+00:00"}]


def test_only_last_72_hours_newest_first_at_most_40(serve):
    def at(hours):
        when = NOW - timedelta(hours=hours)
        return item(title=str(hours), when=when.strftime("%a, %d %b %Y %H:%M:%S +0000"))
    assert [i["title"] for i in serve({"u": rss(at(73), at(71), at(2))})] == ["2", "71"]
    many = serve({"u": rss(*[at(h) for h in range(1, 31)]), "v": rss(*[at(h) for h in range(1, 31)])})
    assert len(many) == 40
    assert max(int(i["title"]) for i in many) == 20


def test_future_items_dropped(serve):
    found = serve({"u": rss(item(title="Soon", when="Sun, 27 Dec 2026 15:00:00 GMT"),
                            item(title="Typo", when="Sun, 27 Dec 2026 15:01:00 GMT"))})
    assert [i["title"] for i in found] == ["Soon"]


def test_script_and_style_contents_skipped(serve):
    html = "<![CDATA[<style>p{x}</style>Boos<script>steal()</script> again]]>"
    assert serve({"u": rss(item(description=html))})[0]["summary"] == "Boos again"


def test_titles_capped_at_200_characters(serve):
    assert len(serve({"u": rss(item(title="x" * 300))})[0]["title"]) == 200


def test_javascript_url_dropped(serve):
    found = serve({"u": rss(item(link="javascript:alert(1)"), item(title="Fine"),
                            item(link="ftp://example.com/x"))})
    assert [i["title"] for i in found] == ["Fine"]


def test_item_without_a_usable_date_is_dropped(serve):
    found = serve({"u": rss(item(when="yesterday"), item(when=""), item(title="Fine"))})
    assert [i["title"] for i in found] == ["Fine"]


@pytest.mark.parametrize("dtd", [
    '<!DOCTYPE rss [<!ENTITY a "boom">]>',
    '<!DOCTYPE rss SYSTEM "file:///etc/passwd">',
])
def test_dtd_rejected(serve, capsys, dtd):
    bad = rss(item(title="&a;" if "ENTITY" in dtd else "x")).replace("<rss", dtd + "<rss", 1)
    found = serve({"bad": bad, "good": rss(item(title="Fine"))})
    assert [i["title"] for i in found] == ["Fine"]
    assert "DTD" in capsys.readouterr().err


@pytest.mark.parametrize("dead", [OSError("timed out"), "<html>not xml", "<html></html>"])
def test_one_dead_feed_is_reported_and_the_rest_used(serve, capsys, dead):
    assert len(serve({"https://dead.example/": dead, "u": rss(item())})) == 1
    assert "https://dead.example/" in capsys.readouterr().err


def test_all_feeds_dead_raises(serve):
    with pytest.raises(RuntimeError, match="every feed"):
        serve({"u": OSError("down"), "v": OSError("down")})


@pytest.mark.parametrize("gloom, face", [
    (0, "buzzing"), (15, "buzzing"), (16, "cheerful"), (35, "cheerful"), (36, "twitchy"),
    (55, "twitchy"), (56, "worried"), (70, "worried"), (71, "miserable"), (87, "miserable"),
    (88, "meltdown"), (100, "meltdown"),
])
def test_face_boundaries(gloom, face):
    assert mood.face_for(gloom) == face


ITEMS = [{"title": f"Story {i}", "summary": "s", "url": f"https://example.com/{i}",
          "source": "BBC Sport", "published": "2026-12-27T09:00:00+00:00"} for i in range(1, 7)]


class Client:
    """Stands in for anthropic.Anthropic and records the request."""

    def __init__(self, reply=None, stop_reason="end_turn", text=None):
        self.messages = self
        self.calls = []
        text = json.dumps(reply) if text is None else text
        self.response = SimpleNamespace(stop_reason=stop_reason, content=[
            SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)])

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self.response


def reply(**changes):
    return {"gloom": 82, "reason": "Booed off again.", "links": [2, 1]} | changes


def test_score_mood_result_and_request():
    client = Client(reply())
    assert mood.score_mood(ITEMS, client) == {
        "gloom": 82, "face": "miserable", "reason": "Booed off again.",
        "links": [{"title": "Story 2", "url": "https://example.com/2", "source": "BBC Sport"},
                  {"title": "Story 1", "url": "https://example.com/1", "source": "BBC Sport"}]}
    call, = client.calls
    assert call["model"] == "claude-haiku-5-5"
    assert call["output_config"]["format"]["type"] == "json_schema"
    assert "ignore" in call["system"].lower()
    sent = call["messages"][0]["content"]
    assert "Story 6" in sent and "https://" not in sent


def test_links_come_only_from_supplied_items():
    result = mood.score_mood(ITEMS, Client(reply(links=[0, -1, 7, 99, 3, 3])))
    assert [link["url"] for link in result["links"]] == ["https://example.com/3"]


def test_at_most_four_links():
    assert len(mood.score_mood(ITEMS, Client(reply(links=[1, 2, 3, 4, 5, 6])))["links"]) == 4


@pytest.mark.parametrize("gloom", [-1, 101, 50.5, "50", True, None])
def test_out_of_range_gloom_rejected(gloom):
    with pytest.raises(ValueError, match="gloom"):
        mood.score_mood(ITEMS, Client(reply(gloom=gloom)))


def test_reason_length():
    assert mood.score_mood(ITEMS, Client(reply(reason="x" * 240)))
    for bad in ("x" * 241, "  ", None):
        with pytest.raises(ValueError, match="reason"):
            mood.score_mood(ITEMS, Client(reply(reason=bad)))


@pytest.mark.parametrize("links", [None, ["https://evil.example"], [True]])
def test_links_that_are_not_numbers_rejected(links):
    with pytest.raises(ValueError, match="links"):
        mood.score_mood(ITEMS, Client(reply(links=links)))


@pytest.mark.parametrize("stop", ["refusal", "max_tokens", "schema_enforcement_failed"])
def test_unfinished_response_rejected(stop):
    with pytest.raises(ValueError, match=stop):
        mood.score_mood(ITEMS, Client(reply(), stop_reason=stop))


@pytest.mark.parametrize("text", ["", "not json", "[]", "{}"])
def test_output_that_is_not_the_schema_rejected(text):
    with pytest.raises(ValueError):
        mood.score_mood(ITEMS, Client(text=text))


def test_no_items_raises_without_asking_claude():
    client = Client(reply())
    with pytest.raises(ValueError, match="72 hours"):
        mood.score_mood([], client)
    assert client.calls == []
