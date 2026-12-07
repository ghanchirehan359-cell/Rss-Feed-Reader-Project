# RSS Feed Reader

A responsive RSS and Atom reader that brings public feeds into one local dashboard. Follow sources, refresh them on demand, search and filter headlines, keep track of read status, and save bookmarks. Full publisher articles are opened at their original websites; this project does not republish their copyrighted content.

## Student and project

- **Student:** Mohammad Rehan Zahirbhai Ghanchi
- **Enrollment number:** 2410040424
- **Project name:** RSS Feed Reader
- **Project type:** Feed Reader

## Features

- Validate and add public RSS 2.0, RSS 1.0, and Atom feed URLs.
- Dashboard with feed, article, unread, and bookmark totals.
- Add, rename, delete, and individually or collectively refresh feeds.
- Article title search, feed source filter, and publication date range.
- Read/unread state and persistent bookmarks.
- Feed health and last refresh time.
- Conditional HTTP requests using ETag and Last-Modified when available.
- SQLite persistence and duplicate protection for feeds and feed entries.
- Responsive interface, CSRF-protected forms, and deletion confirmation.

## Technology

Python 3, Flask, Flask-WTF, feedparser, requests, SQLite, HTML, CSS, JavaScript, Bootstrap 5, and Bootstrap Icons.

## Project structure

```text
RSS_Feed_Reader/
├── app.py
├── config.py
├── database.py
├── feed_manager.py
├── requirements.txt
├── README.md
├── database/
│   └── rss_reader.db          # created automatically on first run
├── templates/
│   ├── base.html
│   ├── index.html
│   ├── feeds.html
│   ├── bookmarks.html
│   ├── about.html
│   └── error.html
├── static/
│   ├── css/style.css
│   ├── js/script.js
│   └── images/
└── tests/
    └── test_app.py
```

## Install and run

From the project directory:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py
```

Open **http://127.0.0.1:5070**. The database and tables are initialized automatically. To use a non-default database path or a production secret key, set `RSS_READER_DATABASE` or `RSS_READER_SECRET_KEY` in the environment before starting the application. The built-in secret key is for local development only.

Run automated tests:

```powershell
python -m pytest
```

## Using the reader

1. Select **My feeds**, enter the public RSS or Atom URL, optionally set a display name, and choose **Validate and add feed**. The URL is fetched and checked before it is saved.
2. Select **Refresh all feeds** on the dashboard or **Refresh** next to one source. A failed refresh changes its health status but leaves previously stored articles intact.
3. Use the dashboard search box to search article titles. Use the source selector and date fields to narrow the results.
4. Choose **Mark read** or **Mark unread** on an article to update your reading status.
5. Choose **Save** to bookmark a story. Open **Bookmarks** to read saved links or remove a bookmark.
6. On **My feeds**, use the pencil to rename a source or the trash icon to remove it and its saved articles. Removal requires confirmation.
7. **Read article** and the external-link icon open the publisher's original article in a new tab.

## Storage and behavior

SQLite data is stored in `database/rss_reader.db` by default. The `feeds` table records source URLs, health, validators, and refresh times. The `articles` table stores a stable per-feed identifier, title, publisher link, publication date, summary, read state, and bookmark state. A unique feed/identifier constraint prevents duplicate entries; feed deletion cascades to its articles.

Supported input is public HTTP(S) RSS and Atom XML. Feed retrieval has connection/read timeouts, redirects are rejected, and URLs resolving to private or local addresses are blocked. ETag and Last-Modified headers are sent conditionally when the publisher supports them. Missing publication dates are displayed as unavailable. Malformed feeds, network failures, duplicate feeds, and invalid input produce user-facing messages without exposing internal exceptions.

## Limitations

- The app is designed for local, single-user use; it does not provide accounts or synchronization.
- Only public HTTP(S) feed URLs are accepted. Redirecting feeds must be added using their final URL.
- Refreshes are user initiated; scheduled background refresh and push notifications are not included.
- Publisher links remain the canonical source. The reader stores feed summaries, not full article content.
- Bootstrap, Bootstrap Icons, and the optional font are loaded from public CDNs.

