from datetime import date, datetime, timedelta, timezone
from email.utils import format_datetime
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from flask import Blueprint, Response, abort, current_app, render_template, request, send_from_directory, url_for

from .db import get_db
from .genres import GENRES, genre_list
from .util import today_local

bp = Blueprint("public", __name__)

BOT_HINTS = ("bot", "crawl", "spider", "slurp", "curl", "wget", "python-requests", "headless")

GIG_COLUMNS = """
    g.id, g.venue_id, g.title, g.gig_date, g.start_time, g.price, g.ticket_url,
    g.youtube_id, g.social_url, g.flyer, g.description, g.featured,
    v.name AS venue_name, v.slug AS venue_slug, v.town AS town,
    v.address AS venue_address, v.website AS venue_website, v.instagram AS venue_instagram,
    COALESCE(g.youtube_id, (
        SELECT p.youtube_id FROM gig_performers gp JOIN performers p ON p.id = gp.performer_id
        WHERE gp.gig_id = g.id AND p.youtube_id IS NOT NULL LIMIT 1
    )) AS display_youtube_id,
    COALESCE(g.social_url, (
        SELECT p.social_url FROM gig_performers gp JOIN performers p ON p.id = gp.performer_id
        WHERE gp.gig_id = g.id AND p.social_url IS NOT NULL LIMIT 1
    )) AS display_social_url,
    COALESCE(NULLIF(g.genre, ''), (
        SELECT group_concat(p.genre, '') FROM gig_performers gp JOIN performers p ON p.id = gp.performer_id
        WHERE gp.gig_id = g.id AND p.genre IS NOT NULL
    )) AS display_genre
"""
GIG_FROM = "FROM gigs g JOIN venues v ON v.id = g.venue_id"


@bp.after_request
def cache_and_count(resp):
    if request.method != "GET" or resp.status_code != 200 or resp.mimetype != "text/html":
        return resp
    resp.headers.setdefault("Cache-Control", "public, max-age=300")
    ua = (request.user_agent.string or "").lower()
    if any(hint in ua for hint in BOT_HINTS):
        return resp
    try:
        db = get_db()
        db.execute(
            "INSERT INTO page_views (day, path, views) VALUES (?, ?, 1) "
            "ON CONFLICT(day, path) DO UPDATE SET views = views + 1",
            (today_local().isoformat(), request.path),
        )
        db.commit()
    except Exception:  # analytics must never break a page
        current_app.logger.exception("page view count failed")
    return resp


@bp.get("/")
def index():
    db = get_db()
    today = today_local()
    rows = db.execute(
        f"SELECT {GIG_COLUMNS} {GIG_FROM} WHERE g.gig_date >= ? "
        "ORDER BY g.gig_date, g.featured DESC, g.start_time, g.title",
        (today.isoformat(),),
    ).fetchall()
    # Genre filter: only offer genres that actually have an upcoming gig, with counts.
    genre_counts = {}
    for row in rows:
        for slug, _label in genre_list(row["display_genre"]):
            genre_counts[slug] = genre_counts.get(slug, 0) + 1
    genre_options = [(slug, label, genre_counts[slug]) for slug, label in GENRES if slug in genre_counts]
    active_genre = request.args.get("genre", "").strip().lower()
    if active_genre not in genre_counts:
        active_genre = ""
    if active_genre:
        rows = [r for r in rows if active_genre in dict(genre_list(r["display_genre"]))]
    featured = [row for row in rows if row["featured"]][:6]
    groups = []
    for row in rows:
        if not groups or groups[-1][0] != row["gig_date"]:
            groups.append((row["gig_date"], []))
        groups[-1][1].append(row)
    latest_stories = db.execute(
        "SELECT id, slug, title, category, excerpt, hero_image FROM stories "
        "WHERE published = 1 ORDER BY published_at DESC LIMIT 3"
    ).fetchall()
    return render_template(
        "index.html",
        groups=groups,
        featured=featured,
        latest_stories=latest_stories,
        genre_options=genre_options,
        active_genre=active_genre,
        today=today.isoformat(),
        tomorrow=(today + timedelta(days=1)).isoformat(),
    )


@bp.get("/gig/<int:gig_id>")
def gig(gig_id):
    db = get_db()
    row = db.execute(f"SELECT {GIG_COLUMNS} {GIG_FROM} WHERE g.id = ?", (gig_id,)).fetchone()
    if row is None:
        abort(404)
    same_night = db.execute(
        f"SELECT {GIG_COLUMNS} {GIG_FROM} WHERE g.gig_date = ? AND g.id != ? "
        "ORDER BY g.featured DESC, g.start_time, g.title LIMIT 8",
        (row["gig_date"], gig_id),
    ).fetchall()
    more_at_venue = db.execute(
        f"SELECT {GIG_COLUMNS} {GIG_FROM} WHERE g.venue_id = ? AND g.id != ? AND g.gig_date >= ? "
        "ORDER BY g.gig_date, g.start_time LIMIT 6",
        (row["venue_id"], gig_id, today_local().isoformat()),
    ).fetchall()
    performers = db.execute(
        "SELECT p.slug, p.name, p.spotify FROM performers p JOIN gig_performers gp ON gp.performer_id = p.id "
        "WHERE gp.gig_id = ? ORDER BY p.name",
        (gig_id,),
    ).fetchall()
    return render_template(
        "gig.html", gig=row, same_night=same_night, more_at_venue=more_at_venue, performers=performers
    )


@bp.get("/venues")
def venues():
    db = get_db()
    rows = db.execute("SELECT slug, name, town FROM venues ORDER BY name").fetchall()
    options = [
        {"id": r["slug"], "label": f"{r['name']} · {r['town']}", "url": url_for("public.venue", slug=r["slug"])}
        for r in rows
    ]
    return render_template("venues.html", options=options, count=len(options))


@bp.get("/venue/<slug>")
def venue(slug):
    db = get_db()
    row = db.execute("SELECT * FROM venues WHERE slug = ?", (slug,)).fetchone()
    if row is None:
        abort(404)
    today = today_local().isoformat()
    gigs = db.execute(
        f"SELECT {GIG_COLUMNS} {GIG_FROM} WHERE g.venue_id = ? AND g.gig_date >= ? "
        "ORDER BY g.gig_date, g.start_time",
        (row["id"], today),
    ).fetchall()
    past = db.execute(
        f"SELECT {GIG_COLUMNS} {GIG_FROM} WHERE g.venue_id = ? AND g.gig_date < ? "
        "ORDER BY g.gig_date DESC LIMIT 12",
        (row["id"], today),
    ).fetchall()
    return render_template("venue.html", venue=row, gigs=gigs, past=past)


def _rfc822(stamp: str | None) -> str:
    """SQLite 'YYYY-MM-DD HH:MM:SS' (UTC) -> RFC 822 date for RSS."""
    try:
        dt = datetime.strptime(stamp or "", "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        dt = datetime.now(timezone.utc)
    return format_datetime(dt)


def _nice_time(hhmm: str | None) -> str:
    if not hhmm:
        return ""
    try:
        h, m = (int(x) for x in hhmm.split(":")[:2])
    except ValueError:
        return ""
    suffix = "am" if h < 12 else "pm"
    return f"{h % 12 or 12}{'' if m == 0 else f':{m:02d}'}{suffix}"


@bp.get("/feed.xml")
def feed_xml():
    """RSS 2.0 feed of upcoming gigs. Optional ?venue=<slug> limits it to one venue."""
    db = get_db()
    today = today_local().isoformat()
    venue_slug = request.args.get("venue", "").strip().lower()
    sql = f"SELECT {GIG_COLUMNS}, g.created_at, g.updated_at {GIG_FROM} WHERE g.gig_date >= ?"
    args = [today]
    channel_title = f"{current_app.config['SITE_NAME']} - upcoming gigs"
    if venue_slug:
        v = db.execute("SELECT name FROM venues WHERE slug = ?", (venue_slug,)).fetchone()
        if v is None:
            abort(404)
        sql += " AND v.slug = ?"
        args.append(venue_slug)
        channel_title = f"{current_app.config['SITE_NAME']} - {v['name']}"
    rows = db.execute(sql + " ORDER BY g.gig_date, g.start_time, g.title LIMIT 1000", args).fetchall()

    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">',
        "<channel>",
        f"<title>{escape(channel_title)}</title>",
        f"<link>{escape(url_for('public.index', _external=True))}</link>",
        "<description>Live music in Byron Bay and the Northern Rivers.</description>",
        "<language>en-au</language>",
        f"<lastBuildDate>{_rfc822(max((r['updated_at'] for r in rows), default=None))}</lastBuildDate>",
        f'<atom:link href="{escape(request.url)}" rel="self" type="application/rss+xml"/>',
    ]
    for r in rows:
        when = date.fromisoformat(r["gig_date"]).strftime("%a ") + str(int(r["gig_date"][8:10])) + date.fromisoformat(r["gig_date"]).strftime(" %b")
        time_txt = _nice_time(r["start_time"])
        headline = f"{r['title']} - {r['venue_name']}, {when}" + (f" {time_txt}" if time_txt else "")
        details = [f"{r['venue_name']}, {r['town']}" if r["town"] else r["venue_name"], when + (f" {time_txt}" if time_txt else "")]
        if r["price"]:
            details.append(str(r["price"]))
        body = " | ".join(details)
        if r["description"]:
            body += "\n\n" + r["description"]
        link = url_for("public.gig", gig_id=r["id"], _external=True)
        parts += [
            "<item>",
            f"<title>{escape(headline)}</title>",
            f"<link>{escape(link)}</link>",
            f'<guid isPermaLink="true">{escape(link)}</guid>',
            f"<pubDate>{_rfc822(r['created_at'])}</pubDate>",
            f"<description>{escape(body)}</description>",
            "</item>",
        ]
    parts += ["</channel>", "</rss>"]
    resp = Response("\n".join(parts), mimetype="application/rss+xml")
    resp.headers["Cache-Control"] = "public, max-age=300"
    return resp


def _ics_text(value: str) -> str:
    return (value or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r\n", "\n").replace("\n", "\\n")


def _ics_fold(line: str) -> list[str]:
    """Fold a content line to at most 75 octets per RFC 5545 (never splitting a UTF-8 character)."""
    out, cur, size = [], "", 0
    for ch in line:
        n = len(ch.encode("utf-8"))
        if size + n > (75 if not out else 74):
            out.append(cur)
            cur, size = "", 0
        cur += ch
        size += n
    out.append(cur)
    return [out[0]] + [" " + x for x in out[1:]]


@bp.get("/calendar.ics")
def calendar_ics():
    """iCalendar feed of upcoming gigs for Google/Apple Calendar. Optional ?venue=<slug>."""
    db = get_db()
    today = today_local().isoformat()
    venue_slug = request.args.get("venue", "").strip().lower()
    sql = f"SELECT {GIG_COLUMNS}, g.updated_at {GIG_FROM} WHERE g.gig_date >= ?"
    args = [today]
    cal_name = f"{current_app.config['SITE_NAME']} gigs"
    if venue_slug:
        v = db.execute("SELECT name FROM venues WHERE slug = ?", (venue_slug,)).fetchone()
        if v is None:
            abort(404)
        sql += " AND v.slug = ?"
        args.append(venue_slug)
        cal_name = f"{current_app.config['SITE_NAME']} - {v['name']}"
    rows = db.execute(sql + " ORDER BY g.gig_date, g.start_time, g.title LIMIT 500", args).fetchall()

    tz = ZoneInfo(current_app.config["TIMEZONE"])
    host = request.host.split(":")[0]
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//The Bunj//Gig guide//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_ics_text(cal_name)}",
        "X-WR-CALDESC:Live music in Byron Bay and the Northern Rivers",
        f"X-WR-TIMEZONE:{current_app.config['TIMEZONE']}",
        "REFRESH-INTERVAL;VALUE=DURATION:PT6H",
        "X-PUBLISHED-TTL:PT6H",
    ]
    for r in rows:
        try:
            day = date.fromisoformat(r["gig_date"])
        except ValueError:
            continue
        try:
            h, m = (int(x) for x in (r["start_time"] or "").split(":")[:2])
            start = datetime(day.year, day.month, day.day, h, m, tzinfo=tz).astimezone(timezone.utc)
            dtstart = f"DTSTART:{start:%Y%m%dT%H%M%SZ}"
        except ValueError:
            dtstart = f"DTSTART;VALUE=DATE:{day:%Y%m%d}"
        try:
            stamp = datetime.strptime(r["updated_at"] or "", "%Y-%m-%d %H:%M:%S")
        except ValueError:
            stamp = datetime.now(timezone.utc)
        place = ", ".join(x for x in (r["venue_name"], r["venue_address"], r["town"]) if x)
        desc = " | ".join(x for x in (str(r["price"]) if r["price"] else "", r["description"] or "") if x)
        lines += [
            "BEGIN:VEVENT",
            f"UID:gig-{r['id']}@{host}",
            f"DTSTAMP:{stamp:%Y%m%dT%H%M%SZ}",
            dtstart,
            f"SUMMARY:{_ics_text(r['title'])}",
            f"LOCATION:{_ics_text(place)}",
            f"URL:{url_for('public.gig', gig_id=r['id'], _external=True)}",
        ]
        if desc:
            lines.append(f"DESCRIPTION:{_ics_text(desc)}")
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    body = "\r\n".join(folded for line in lines for folded in _ics_fold(line)) + "\r\n"
    resp = Response(body, mimetype="text/calendar")
    resp.headers["Cache-Control"] = "public, max-age=300"
    return resp


@bp.get("/uploads/<path:filename>")
def uploads(filename):
    return send_from_directory(current_app.config["UPLOAD_DIR"], filename, max_age=86400)


@bp.get("/healthz")
def healthz():
    return {"ok": True}


@bp.get("/robots.txt")
def robots_txt():
    body = "\n".join([
        "User-agent: *",
        "Disallow: /admin/",
        "Disallow: /api/",
        f"Sitemap: {url_for('public.sitemap_xml', _external=True)}",
        "",
    ])
    return Response(body, mimetype="text/plain")


@bp.get("/sitemap.xml")
def sitemap_xml():
    db = get_db()
    today = today_local().isoformat()
    urls = [
        {"loc": url_for("public.index", _external=True)},
        {"loc": url_for("public.stories", _external=True)},
        {"loc": url_for("public.venues", _external=True)},
        {"loc": url_for("public.jam_nights", _external=True)},
        {"loc": url_for("public.doofs", _external=True)},
        {"loc": url_for("public.genres", _external=True)},
        {"loc": url_for("public.book_videography", _external=True)},
        {"loc": url_for("public.performers", _external=True)},
        {"loc": url_for("public.support", _external=True)},
    ]
    for row in db.execute(
        "SELECT slug, updated_at FROM stories WHERE published = 1"
    ).fetchall():
        urls.append({
            "loc": url_for("public.story", slug=row["slug"], _external=True),
            "lastmod": (row["updated_at"] or "")[:10],
        })
    for row in db.execute("SELECT slug FROM venues ORDER BY slug").fetchall():
        urls.append({"loc": url_for("public.venue", slug=row["slug"], _external=True)})
    for row in db.execute("SELECT slug FROM performers ORDER BY slug").fetchall():
        urls.append({"loc": url_for("public.performer", slug=row["slug"], _external=True)})
    for row in db.execute(
        "SELECT id FROM gigs WHERE gig_date >= ? ORDER BY id", (today,)
    ).fetchall():
        urls.append({"loc": url_for("public.gig", gig_id=row["id"], _external=True)})

    parts = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for u in urls:
        parts.append("  <url>")
        parts.append(f"    <loc>{u['loc']}</loc>")
        if u.get("lastmod"):
            parts.append(f"    <lastmod>{u['lastmod']}</lastmod>")
        parts.append("  </url>")
    parts.append("</urlset>")
    return Response("\n".join(parts), mimetype="application/xml")


# Registers additional routes (stories, comments, performers, support, jam nights) onto this same blueprint.
from . import routes_stories  # noqa: E402,F401
from . import routes_performers  # noqa: E402,F401
from . import routes_support  # noqa: E402,F401
from . import routes_jam_nights  # noqa: E402,F401
from . import routes_doofs  # noqa: E402,F401
from . import routes_genres  # noqa: E402,F401
from . import routes_book  # noqa: E402,F401
