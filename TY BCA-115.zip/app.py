from datetime import datetime, timezone
from pathlib import Path

from flask import Flask, abort, flash, redirect, render_template, request, url_for
from flask_wtf.csrf import CSRFError, CSRFProtect

import config
from database import close_db, get_db, init_db
from feed_manager import FeedError, fetch_feed, validate_feed_url


csrf = CSRFProtect()


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=config.SECRET_KEY,
        DATABASE=str(config.DATABASE_PATH),
        MAX_CONTENT_LENGTH=64 * 1024,
    )
    if test_config:
        app.config.update(test_config)

    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
    init_db(app.config["DATABASE"])
    app.teardown_appcontext(close_db)
    csrf.init_app(app)

    def format_datetime(value):
        if not value:
            return ""
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            return parsed.strftime("%b %d, %Y")
        except (TypeError, ValueError):
            return str(value)

    app.add_template_filter(format_datetime, "datetimeformat")

    @app.context_processor
    def inject_sidebar_counts():
        db = get_db()
        return {
            "nav_unread_count": db.execute("SELECT COUNT(*) FROM articles WHERE is_read = 0").fetchone()[0],
            "nav_bookmark_count": db.execute("SELECT COUNT(*) FROM articles WHERE is_bookmarked = 1").fetchone()[0],
        }

    def now_iso():
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    def safe_return_url(default_endpoint="index"):
        target = request.form.get("next", "")
        if target.startswith("/") and not target.startswith("//"):
            return target
        return url_for(default_endpoint)

    def save_entries(db, feed_id, entries):
        created_at = now_iso()
        for item in entries:
            db.execute(
                """INSERT INTO articles
                   (feed_id, guid, title, link, published, summary, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(feed_id, guid) DO NOTHING""",
                (feed_id, item["guid"], item["title"], item["link"], item["published"], item["summary"], created_at),
            )

    def refresh_one(feed):
        result = fetch_feed(feed["url"], feed["etag"], feed["modified"])
        db = get_db()
        db.execute(
            "UPDATE feeds SET status = ?, last_refreshed = ?, etag = ?, modified = ?, name = ? WHERE id = ?",
            (
                "Healthy",
                now_iso(),
                result["etag"],
                result["modified"],
                result["title"] or feed["name"],
                feed["id"],
            ),
        )
        if not result.get("not_modified"):
            save_entries(db, feed["id"], result["entries"])
        db.commit()
        return len(result["entries"])

    @app.get("/")
    def index():
        db = get_db()
        mode = request.args.get("view", "recent")
        if mode not in ("recent", "all", "unread", "bookmarked"):
            mode = "recent"
        search = request.args.get("q", "").strip()[:200]
        feed_id = request.args.get("feed_id", "").strip()
        date_from = request.args.get("date_from", "").strip()
        date_to = request.args.get("date_to", "").strip()
        conditions = []
        params = []
        if mode == "unread":
            conditions.append("a.is_read = 0")
        elif mode == "bookmarked":
            conditions.append("a.is_bookmarked = 1")
        if search:
            conditions.append("a.title LIKE ?")
            params.append(f"%{search}%")
        if feed_id.isdigit():
            conditions.append("a.feed_id = ?")
            params.append(int(feed_id))
        if date_from:
            conditions.append("date(a.published) >= date(?)")
            params.append(date_from)
        if date_to:
            conditions.append("date(a.published) <= date(?)")
            params.append(date_to)
        where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        ordering = "a.published IS NULL, a.published DESC, a.id DESC"
        limit = "" if mode != "recent" or search or feed_id or date_from or date_to else "LIMIT 12"
        articles = db.execute(
            f"""SELECT a.*, f.name AS feed_name FROM articles a
                JOIN feeds f ON f.id = a.feed_id {where}
                ORDER BY {ordering} {limit}""",
            params,
        ).fetchall()
        stats = {
            "feeds": db.execute("SELECT COUNT(*) FROM feeds").fetchone()[0],
            "articles": db.execute("SELECT COUNT(*) FROM articles").fetchone()[0],
            "unread": db.execute("SELECT COUNT(*) FROM articles WHERE is_read = 0").fetchone()[0],
            "bookmarks": db.execute("SELECT COUNT(*) FROM articles WHERE is_bookmarked = 1").fetchone()[0],
        }
        feeds = db.execute("SELECT id, name FROM feeds ORDER BY name COLLATE NOCASE").fetchall()
        return render_template(
            "index.html", articles=articles, feeds=feeds, stats=stats, mode=mode,
            search=search, selected_feed=feed_id, date_from=date_from, date_to=date_to,
        )

    @app.get("/feeds")
    def feeds():
        rows = get_db().execute(
            """SELECT f.*, COUNT(a.id) AS article_count,
                      SUM(CASE WHEN a.is_read = 0 THEN 1 ELSE 0 END) AS unread_count
               FROM feeds f LEFT JOIN articles a ON a.feed_id = f.id
               GROUP BY f.id ORDER BY f.created_at DESC"""
        ).fetchall()
        return render_template("feeds.html", feeds=rows)

    @app.post("/feeds/add")
    def add_feed():
        name = request.form.get("name", "").strip()[:255]
        feed_url = request.form.get("url", "").strip()
        try:
            feed_url = validate_feed_url(feed_url)
            existing = get_db().execute("SELECT id FROM feeds WHERE url = ?", (feed_url,)).fetchone()
            if existing:
                flash("That feed URL has already been added.", "warning")
                return redirect(url_for("feeds"))
            result = fetch_feed(feed_url)
            feed_name = name or result["title"] or feed_url
            db = get_db()
            cursor = db.execute(
                "INSERT INTO feeds (name, url, status, last_refreshed, etag, modified, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (feed_name, feed_url, "Healthy", now_iso(), result["etag"], result["modified"], now_iso()),
            )
            save_entries(db, cursor.lastrowid, result["entries"])
            db.commit()
            flash(f"Feed added successfully ({len(result['entries'])} articles imported).", "success")
        except FeedError as exc:
            flash(str(exc), "danger")
        except Exception:
            get_db().rollback()
            app.logger.exception("Unable to save a feed")
            flash("The feed could not be saved. Please try again.", "danger")
        return redirect(url_for("feeds"))

    @app.post("/feeds/rename/<int:feed_id>")
    def rename_feed(feed_id):
        name = request.form.get("name", "").strip()[:255]
        if not name:
            flash("Feed name cannot be empty.", "danger")
        else:
            cursor = get_db().execute("UPDATE feeds SET name = ? WHERE id = ?", (name, feed_id))
            get_db().commit()
            if cursor.rowcount:
                flash("Feed renamed.", "success")
            else:
                abort(404)
        return redirect(url_for("feeds"))

    @app.post("/feeds/delete/<int:feed_id>")
    def delete_feed(feed_id):
        db = get_db()
        cursor = db.execute("DELETE FROM feeds WHERE id = ?", (feed_id,))
        db.commit()
        if not cursor.rowcount:
            abort(404)
        flash("Feed and its saved articles were removed.", "success")
        return redirect(url_for("feeds"))

    @app.post("/feeds/refresh/<int:feed_id>")
    def refresh_feed(feed_id):
        feed = get_db().execute("SELECT * FROM feeds WHERE id = ?", (feed_id,)).fetchone()
        if feed is None:
            abort(404)
        try:
            count = refresh_one(feed)
            flash(f"{feed['name']} refreshed ({count} feed entries checked).", "success")
        except FeedError as exc:
            get_db().execute("UPDATE feeds SET status = ? WHERE id = ?", ("Failed", feed_id))
            get_db().commit()
            flash(f"{feed['name']} could not be refreshed: {exc}", "danger")
        return redirect(url_for("feeds"))

    @app.post("/feeds/refresh-all")
    def refresh_all_feeds():
        rows = get_db().execute("SELECT * FROM feeds ORDER BY name COLLATE NOCASE").fetchall()
        successes = 0
        failures = []
        for feed in rows:
            try:
                refresh_one(feed)
                successes += 1
            except FeedError:
                get_db().execute("UPDATE feeds SET status = ? WHERE id = ?", ("Failed", feed["id"]))
                get_db().commit()
                failures.append(feed["name"])
        if failures:
            flash(f"Refreshed {successes} feed(s); {len(failures)} failed: {', '.join(failures)}.", "warning")
        else:
            flash(f"All {successes} feed(s) refreshed successfully.", "success")
        return redirect(url_for("index"))

    @app.post("/article/read/<int:article_id>")
    def mark_read(article_id):
        cursor = get_db().execute("UPDATE articles SET is_read = 1 WHERE id = ?", (article_id,))
        get_db().commit()
        if not cursor.rowcount:
            abort(404)
        return redirect(safe_return_url())

    @app.post("/article/unread/<int:article_id>")
    def mark_unread(article_id):
        cursor = get_db().execute("UPDATE articles SET is_read = 0 WHERE id = ?", (article_id,))
        get_db().commit()
        if not cursor.rowcount:
            abort(404)
        return redirect(safe_return_url())

    @app.post("/article/bookmark/<int:article_id>")
    def toggle_bookmark(article_id):
        cursor = get_db().execute(
            "UPDATE articles SET is_bookmarked = CASE is_bookmarked WHEN 1 THEN 0 ELSE 1 END WHERE id = ?",
            (article_id,),
        )
        get_db().commit()
        if not cursor.rowcount:
            abort(404)
        return redirect(safe_return_url())

    @app.get("/bookmarks")
    def bookmarks():
        articles = get_db().execute(
            """SELECT a.*, f.name AS feed_name FROM articles a JOIN feeds f ON f.id = a.feed_id
               WHERE a.is_bookmarked = 1 ORDER BY a.published IS NULL, a.published DESC, a.id DESC"""
        ).fetchall()
        return render_template("bookmarks.html", articles=articles)

    @app.get("/about")
    def about():
        return render_template("about.html")

    @app.errorhandler(404)
    def not_found(_error):
        return render_template("error.html", code=404, message="The page or item you requested could not be found."), 404

    @app.errorhandler(CSRFError)
    def csrf_error(_error):
        return render_template("error.html", code=400, message="Your form session expired. Reload the page and try again."), 400

    @app.errorhandler(500)
    def internal_error(_error):
        app.logger.exception("An unexpected application error occurred")
        return render_template("error.html", code=500, message="Something went wrong. Please try again."), 500

    return app


app = create_app()


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5070, debug=False)
