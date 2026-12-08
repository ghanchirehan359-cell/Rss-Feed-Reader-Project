import calendar
import hashlib
import ipaddress
import socket
from datetime import datetime, timezone
from urllib.parse import urlsplit

import feedparser
import requests

from config import REQUEST_TIMEOUT


class FeedError(ValueError):
    """A safe, user-presentable feed validation or retrieval error."""


def validate_feed_url(url):
    value = (url or "").strip()
    try:
        parsed = urlsplit(value)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise FeedError("Enter a valid HTTP or HTTPS feed URL.")
        if parsed.username or parsed.password:
            raise FeedError("Feed URLs must not contain embedded credentials.")
        if parsed.port and not 1 <= parsed.port <= 65535:
            raise FeedError("The feed URL has an invalid port.")
    except ValueError as exc:
        if isinstance(exc, FeedError):
            raise
        raise FeedError("Enter a valid HTTP or HTTPS feed URL.") from exc

    hostname = parsed.hostname.rstrip(".").lower()
    if hostname == "localhost" or hostname.endswith(".localhost") or hostname.endswith(".local"):
        raise FeedError("Local network feed URLs are not allowed.")

    try:
        addresses = {ipaddress.ip_address(hostname)}
    except ValueError:
        try:
            addresses = {
                ipaddress.ip_address(result[4][0])
                for result in socket.getaddrinfo(hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
            }
        except (OSError, ValueError) as exc:
            raise FeedError("The feed host could not be resolved.") from exc

    if not addresses or any(not address.is_global for address in addresses):
        raise FeedError("Feed URLs must resolve to a public network address.")
    return value


def _entry_identifier(entry):
    for key in ("id", "guid", "link"):
        value = entry.get(key)
        if value:
            return str(value).strip()
    fallback = "\x1f".join(
        str(entry.get(key, "") or "").strip()
        for key in ("title", "published", "updated", "summary")
    )
    return hashlib.sha256(fallback.encode("utf-8")).hexdigest()


def _published_date(entry):
    for key in ("published_parsed", "updated_parsed", "created_parsed"):
        value = entry.get(key)
        if value:
            try:
                return datetime.fromtimestamp(calendar.timegm(value), timezone.utc).isoformat()
            except (OverflowError, TypeError, ValueError):
                continue
    return None


def _normalize_entries(parsed):
    articles = []
    for entry in parsed.entries:
        title = str(entry.get("title", "") or "").strip() or "Untitled article"
        link = str(entry.get("link", "") or "").strip()
        try:
            parsed_link = urlsplit(link)
        except ValueError:
            continue
        if (
            parsed_link.scheme.lower() not in ("http", "https")
            or not parsed_link.hostname
            or parsed_link.username
            or parsed_link.password
        ):
            continue
        articles.append(
            {
                "guid": _entry_identifier(entry),
                "title": title[:1000],
                "link": link[:2048],
                "published": _published_date(entry),
                "summary": str(entry.get("summary", "") or entry.get("description", "") or "")[:10000],
            }
        )
    return articles


def fetch_feed(url, etag=None, modified=None):
    safe_url = validate_feed_url(url)
    headers = {"User-Agent": "RSS-Feed-Reader/1.0 (+local feed reader)", "Accept": "application/atom+xml, application/rss+xml, application/xml, text/xml, */*"}
    if etag:
        headers["If-None-Match"] = etag
    if modified:
        headers["If-Modified-Since"] = modified

    try:
        response = requests.get(
            safe_url,
            headers=headers,
            timeout=REQUEST_TIMEOUT,
            allow_redirects=False,
        )
        if 300 <= response.status_code < 400:
            if response.status_code == 304:
                return {
                    "title": "",
                    "entries": [],
                    "etag": etag,
                    "modified": modified,
                    "not_modified": True,
                }
            raise FeedError("The feed redirected to another URL. Save the destination feed URL directly.")
        response.raise_for_status()
    except FeedError:
        raise
    except requests.RequestException as exc:
        raise FeedError("The feed could not be reached. Check the URL or try again later.") from exc

    parsed = feedparser.parse(response.content)
    entries = _normalize_entries(parsed)
    title = str(parsed.feed.get("title", "") or "").strip()
    if not entries and not title:
        raise FeedError("The URL did not return a readable RSS or Atom feed.")

    return {
        "title": title[:255],
        "entries": entries,
        "etag": response.headers.get("ETag") or etag,
        "modified": response.headers.get("Last-Modified") or modified,
    }
