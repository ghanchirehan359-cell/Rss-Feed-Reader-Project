from datetime import datetime, timezone

import pytest

import app as app_module
import feed_manager
from database import get_db
from feed_manager import FeedError


def feed_result(title="Test Feed", entries=None):
    return {
        "title": title,
        "entries": entries or [],
        "etag": '"test-etag"',
        "modified": "Wed, 01 Jan 2025 00:00:00 GMT",
    }


@pytest.fixture
def application(tmp_path, monkeypatch):
    monkeypatch.setattr("feed_manager.socket.getaddrinfo", lambda *_args, **_kwargs: [
        (None, None, None, None, ("93.184.216.34", 80))
    ])
    monkeypatch.setattr(app_module, "fetch_feed", lambda *_args, **_kwargs: feed_result(entries=[
        {"guid": "article-1", "title": "A searchable story", "link": "https://example.com/story", "published": datetime.now(timezone.utc).isoformat(), "summary": "Summary"},
        {"guid": "article-2", "title": "Another report", "link": "https://example.com/report", "published": None, "summary": ""},
    ]))
    instance = app_module.create_app({
        "TESTING": True,
        "WTF_CSRF_ENABLED": False,
        "SECRET_KEY": "test-key",
        "DATABASE": str(tmp_path / "test.sqlite"),
    })
    yield instance


@pytest.fixture
def client(application):
    return application.test_client()


def add_test_feed(client):
    return client.post("/feeds/add", data={"url": "https://example.com/rss.xml", "name": ""}, follow_redirects=True)


def test_homepage_loads(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"Your reading" in response.data


def test_add_valid_feed_and_articles(client):
    response = add_test_feed(client)
    assert response.status_code == 200
    assert b"Feed added successfully" in response.data
    with client.application.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM feeds").fetchone()[0] == 1
        assert get_db().execute("SELECT COUNT(*) FROM articles").fetchone()[0] == 2


def test_reject_invalid_feed(client, monkeypatch):
    monkeypatch.setattr(app_module, "fetch_feed", lambda *_args, **_kwargs: (_ for _ in ()).throw(FeedError("Invalid feed.")))
    response = client.post("/feeds/add", data={"url": "https://example.com/bad.xml"}, follow_redirects=True)
    assert b"Invalid feed." in response.data
    with client.application.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM feeds").fetchone()[0] == 0


def test_reject_private_feed_url(client):
    response = client.post("/feeds/add", data={"url": "http://127.0.0.1/private.xml"}, follow_redirects=True)
    assert b"public network address" in response.data
    with client.application.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM feeds").fetchone()[0] == 0


def test_duplicate_feed_prevention(client):
    add_test_feed(client)
    response = add_test_feed(client)
    assert b"already been added" in response.data
    with client.application.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM feeds").fetchone()[0] == 1


def test_search_by_article_title(client):
    add_test_feed(client)
    response = client.get("/?view=all&q=searchable")
    assert b"A searchable story" in response.data
    assert b"Another report" not in response.data


def test_filter_articles_by_feed(client):
    add_test_feed(client)
    response = client.get("/?view=all&feed_id=1")
    assert b"A searchable story" in response.data
    assert b"Another report" in response.data


def test_mark_read_unread_and_bookmark(client):
    add_test_feed(client)
    with client.application.app_context():
        article_id = get_db().execute("SELECT id FROM articles WHERE guid = 'article-1'").fetchone()[0]
    client.post(f"/article/read/{article_id}")
    with client.application.app_context():
        assert get_db().execute("SELECT is_read FROM articles WHERE id = ?", (article_id,)).fetchone()[0] == 1
    client.post(f"/article/unread/{article_id}")
    client.post(f"/article/bookmark/{article_id}")
    with client.application.app_context():
        row = get_db().execute("SELECT is_read, is_bookmarked FROM articles WHERE id = ?", (article_id,)).fetchone()
        assert tuple(row) == (0, 1)
    response = client.get("/bookmarks")
    assert b"A searchable story" in response.data
    client.post(f"/article/bookmark/{article_id}")
    with client.application.app_context():
        assert get_db().execute("SELECT is_bookmarked FROM articles WHERE id = ?", (article_id,)).fetchone()[0] == 0


def test_remove_feed_cascades_articles(client):
    add_test_feed(client)
    response = client.post("/feeds/delete/1", follow_redirects=True)
    assert b"Feed and its saved articles were removed" in response.data
    with client.application.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM feeds").fetchone()[0] == 0
        assert get_db().execute("SELECT COUNT(*) FROM articles").fetchone()[0] == 0


def test_refresh_failure_preserves_saved_articles(client, monkeypatch):
    add_test_feed(client)
    monkeypatch.setattr(app_module, "fetch_feed", lambda *_args, **_kwargs: (_ for _ in ()).throw(FeedError("Unavailable.")))
    response = client.post("/feeds/refresh/1", follow_redirects=True)
    assert b"could not be refreshed" in response.data
    with client.application.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM articles").fetchone()[0] == 2
        assert get_db().execute("SELECT status FROM feeds WHERE id = 1").fetchone()[0] == "Failed"


def test_refresh_does_not_duplicate_articles(client):
    add_test_feed(client)
    client.post("/feeds/refresh/1")
    with client.application.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM articles").fetchone()[0] == 2


def test_rename_feed(client):
    add_test_feed(client)
    response = client.post("/feeds/rename/1", data={"name": "Renamed"}, follow_redirects=True)
    assert b"Renamed" in response.data


def test_conditional_refresh_handles_not_modified_response(monkeypatch):
    class NotModifiedResponse:
        status_code = 304
        headers = {}
        content = b""

        def raise_for_status(self):
            return None

    captured = {}

    def fake_get(_url, **kwargs):
        captured.update(kwargs)
        return NotModifiedResponse()

    monkeypatch.setattr(feed_manager, "validate_feed_url", lambda url: url)
    monkeypatch.setattr(feed_manager.requests, "get", fake_get)
    result = feed_manager.fetch_feed(
        "https://example.com/feed.xml",
        etag='"saved-etag"',
        modified="Wed, 01 Jan 2025 00:00:00 GMT",
    )
    assert result["not_modified"] is True
    assert captured["headers"]["If-None-Match"] == '"saved-etag"'
    assert captured["headers"]["If-Modified-Since"] == "Wed, 01 Jan 2025 00:00:00 GMT"


def test_parser_ignores_non_http_article_links(monkeypatch):
    class FeedResponse:
        status_code = 200
        headers = {}
        content = b"""<rss version="2.0"><channel><title>Example</title><item>
            <title>Unsafe item</title><link>javascript:alert(1)</link></item></channel></rss>"""

        def raise_for_status(self):
            return None

    monkeypatch.setattr(feed_manager, "validate_feed_url", lambda url: url)
    monkeypatch.setattr(feed_manager.requests, "get", lambda *_args, **_kwargs: FeedResponse())
    result = feed_manager.fetch_feed("https://example.com/feed.xml")
    assert result["title"] == "Example"
    assert result["entries"] == []
