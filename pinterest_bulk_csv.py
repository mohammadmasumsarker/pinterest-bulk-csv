#!/usr/bin/env python3
"""Build a Pinterest bulk-upload CSV from a blog feed, sitemap, or CSV.

Pinterest business accounts can bulk-create Pins for free: Settings >
Import content > Upload .csv file. One file may hold up to 200 Pins, and a
future "Publish date" schedules each Pin. This tool turns your existing
posts into that CSV — no third-party service, no API key, no password.

Standard library only. Python 3.9+.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

COLUMNS = ["Title", "Media URL", "Pinterest board", "Description",
           "Link", "Publish date", "Keywords"]
MAX_ROWS_PER_FILE = 200
TITLE_LIMIT = 100
DESCRIPTION_LIMIT = 500
IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".mp4", ".mov")

DEFAULT_TITLE_TEMPLATES = [
    "{short_title}",
    "{short_title} | Easy Recipe to Save",
    "Save This: {short_title}",
    "{short_title} — Step-by-Step Guide",
]
DEFAULT_DESCRIPTION_TEMPLATES = [
    "{short_title}: a reader-favorite recipe with simple ingredients, "
    "clear steps, and make-ahead tips. Tap through for the full recipe.",
    "Planning your menu? Add {short_title_lower} to the list — cozy, "
    "budget-friendly, and easy to follow. Full recipe at the link.",
    "{short_title} made simple: ingredients, step-by-step instructions, "
    "variations, and storage tips. Save this Pin for later.",
]


@dataclass
class Post:
    title: str
    url: str
    image: str = ""
    labels: list = field(default_factory=list)
    summary: str = ""


@dataclass
class PinRow:
    title: str
    media_url: str
    board: str
    description: str
    link: str
    publish_date: str
    keywords: str


def fetch(source: str) -> bytes:
    """Read a local file or fetch an http(s) URL."""
    if re.match(r"https?://", source):
        req = urllib.request.Request(source, headers={"User-Agent": "pinterest-bulk-csv/1.0"})
        with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310 (user-supplied URL)
            return resp.read()
    return Path(source).read_bytes()


def upgrade_blogger_image(url: str) -> str:
    """Blogger feed thumbnails are tiny (/s72-c/). The same image is served
    full-size by swapping the size segment, e.g. /w1280-h1920/."""
    if "googleusercontent.com" in url:
        return re.sub(r"/s\d+[^/]*/", "/w1280-h1920/", url, count=1)
    return url


def parse_blogger_json(raw: bytes) -> list[Post]:
    data = json.loads(raw)
    posts = []
    for entry in data.get("feed", {}).get("entry", []):
        link = next((l["href"] for l in entry.get("link", [])
                     if l.get("rel") == "alternate"), "")
        thumb = entry.get("media$thumbnail", {}).get("url", "")
        posts.append(Post(
            title=entry.get("title", {}).get("$t", "").strip(),
            url=link,
            image=upgrade_blogger_image(thumb),
            labels=[c["term"] for c in entry.get("category", [])],
            summary=entry.get("summary", {}).get("$t", "").strip(),
        ))
    return posts


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def parse_xml(raw: bytes) -> list[Post]:
    """Atom/RSS feeds and sitemaps (sitemap entries have no image/title,
    so they only become Pins when paired with --input-csv data)."""
    root = ET.fromstring(raw)
    posts = []
    for el in root.iter():
        name = _local(el.tag)
        if name in ("entry", "item"):
            title = link = image = ""
            labels = []
            for child in el:
                cname = _local(child.tag)
                if cname == "title":
                    title = (child.text or "").strip()
                elif cname == "link":
                    link = child.get("href") or (child.text or "").strip()
                elif cname == "category":
                    term = child.get("term") or (child.text or "").strip()
                    if term:
                        labels.append(term)
                elif cname in ("thumbnail", "content") and child.get("url"):
                    image = child.get("url")
                elif cname == "enclosure" and child.get("url"):
                    image = child.get("url")
            if title and link:
                posts.append(Post(title, link, upgrade_blogger_image(image), labels))
        elif name == "url":  # sitemap entry
            loc = image = ""
            for child in el:
                cname = _local(child.tag)
                if cname == "loc":
                    loc = (child.text or "").strip()
                elif cname == "image":
                    for sub in child:
                        if _local(sub.tag) == "loc":
                            image = (sub.text or "").strip()
            if loc:
                slug = urlparse(loc).path.rstrip("/").rsplit("/", 1)[-1]
                title = slug.replace("-", " ").title()
                posts.append(Post(title, loc, image))
    return posts


def parse_input_csv(raw: bytes) -> list[Post]:
    text = raw.decode("utf-8-sig")
    posts = []
    for row in csv.DictReader(text.splitlines()):
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        labels = [s.strip() for s in row.get("labels", "").split(";") if s.strip()]
        board = row.get("board", "")
        if board:
            labels.insert(0, f"board:{board}")
        posts.append(Post(
            title=row.get("title", ""),
            url=row.get("url") or row.get("link", ""),
            image=row.get("image") or row.get("media url", ""),
            labels=labels,
            summary=row.get("description", ""),
        ))
    return posts


def load_posts(source: str) -> list[Post]:
    raw = fetch(source)
    stripped = raw.lstrip()
    if stripped.startswith(b"{"):
        return parse_blogger_json(raw)
    if stripped.startswith(b"<"):
        return parse_xml(raw)
    return parse_input_csv(raw)


def short_title(title: str) -> str:
    """'Champagne Cupcakes for New Year's Eve: Light, Sparkling...' ->
    'Champagne Cupcakes for New Year's Eve'."""
    return title.split(":", 1)[0].strip() or title.strip()


def truncate(text: str, limit: int) -> str:
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return cut or text[:limit]


def render(template: str, post: Post) -> str:
    short = short_title(post.title)
    return template.format(
        title=post.title,
        short_title=short,
        short_title_lower=short[:1].lower() + short[1:],
        labels=", ".join(l for l in post.labels if not l.startswith("board:")),
    )


def parse_board_map(spec: str) -> list[tuple[str, str]]:
    """'Label=Board;Other Label=Other Board' -> ordered pairs. Order
    matters: the first label that matches a post wins."""
    pairs = []
    for part in spec.split(";"):
        part = part.strip()
        if part and "=" in part:
            label, board = part.split("=", 1)
            pairs.append((label.strip(), board.strip()))
    return pairs


def pick_board(post: Post, default_board: str,
               board_map: list[tuple[str, str]]) -> str:
    for label in post.labels:
        if label.startswith("board:"):
            return label[len("board:"):]
    label_set = {l.lower() for l in post.labels}
    for label, board in board_map:
        if label.lower() in label_set:
            return board
    return default_board


def schedule_slots(start: date, per_day: int, times: list[time], count: int) -> list[str]:
    """Publish-date strings (UTC) for `count` Pins, `per_day` per day.

    Times are UTC. A time earlier than the day's first time (e.g.
    23:00,02:00 for US evening) rolls into the next UTC day so the
    sequence stays ascending."""
    slots = []
    for i in range(count):
        day = start + timedelta(days=i // per_day)
        t = times[i % len(times)]
        if times and t < times[0]:
            day += timedelta(days=1)
        slots.append(datetime.combine(day, t, tzinfo=timezone.utc)
                     .strftime("%Y-%m-%dT%H:%M:%S"))
    return slots


def build_rows(posts: list[Post], *, default_board: str,
               board_map: list[tuple[str, str]], start: date, per_day: int,
               times: list[time], title_templates: list[str],
               description_templates: list[str],
               pins_per_post: int = 1) -> tuple[list[PinRow], list[str]]:
    rows: list[PinRow] = []
    problems: list[str] = []
    seen: set[tuple[str, str]] = set()
    usable: list[tuple[Post, int, int]] = []
    for post_index, post in enumerate(posts):
        if not post.title or not post.url:
            problems.append(f"skipped post with missing title/url: {post.url or post.title!r}")
            continue
        if not is_public_image_url(post.image):
            problems.append(f"skipped (no public image URL): {post.title!r} image={post.image!r}")
            continue
        for variant in range(pins_per_post):
            usable.append((post, variant, post_index + variant))
    slots = schedule_slots(start, per_day, times, len(usable))
    seen_posts: set[tuple[str, int]] = set()
    for (post, variant, template_index), slot in zip(usable, slots):
        if (post.url.lower(), variant) in seen_posts:
            problems.append(f"duplicate post dropped: {post.title!r}")
            continue
        seen_posts.add((post.url.lower(), variant))
        title = truncate(render(title_templates[template_index % len(title_templates)], post),
                         TITLE_LIMIT)
        key = (post.url.lower(), title.lower())
        if key in seen:
            problems.append(f"duplicate link+title dropped: {title!r}")
            continue
        seen.add(key)
        description = truncate(
            render(description_templates[template_index % len(description_templates)], post),
            DESCRIPTION_LIMIT)
        keywords = ", ".join(
            l for l in post.labels if not l.startswith("board:"))[:500]
        rows.append(PinRow(
            title=title,
            media_url=post.image,
            board=pick_board(post, default_board, board_map),
            description=description,
            link=post.url,
            publish_date=slot,
            keywords=keywords,
        ))
    return rows, problems


def is_public_image_url(url: str) -> bool:
    if not url or not re.match(r"https?://", url):
        return False
    host = urlparse(url).hostname or ""
    if host in ("localhost",) or host.startswith(("127.", "192.168.", "10.")):
        return False
    path = urlparse(url).path.lower()
    return path.endswith(IMAGE_EXTENSIONS) or "googleusercontent.com" in host


def validate_rows(rows: list[PinRow]) -> list[str]:
    problems = []
    for i, row in enumerate(rows, 1):
        if len(row.title) > TITLE_LIMIT:
            problems.append(f"row {i}: title {len(row.title)} chars > {TITLE_LIMIT}")
        if len(row.description) > DESCRIPTION_LIMIT:
            problems.append(f"row {i}: description {len(row.description)} chars > {DESCRIPTION_LIMIT}")
        if not is_public_image_url(row.media_url):
            problems.append(f"row {i}: media URL is not a public image URL: {row.media_url!r}")
        if not row.board:
            problems.append(f"row {i}: missing board")
    return problems


def write_csvs(rows: list[PinRow], out: Path) -> list[Path]:
    """Write one CSV, or split into out-1.csv, out-2.csv... at 200 rows
    (Pinterest's per-file limit)."""
    chunks = [rows[i:i + MAX_ROWS_PER_FILE]
              for i in range(0, len(rows), MAX_ROWS_PER_FILE)] or [[]]
    paths = []
    for idx, chunk in enumerate(chunks, 1):
        path = out if len(chunks) == 1 else out.with_name(f"{out.stem}-{idx}{out.suffix}")
        with path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(COLUMNS)
            for row in chunk:
                writer.writerow([row.title, row.media_url, row.board,
                                 row.description, row.link, row.publish_date,
                                 row.keywords])
        paths.append(path)
    return paths


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Build a Pinterest bulk-upload CSV from a blog feed, "
                    "sitemap, or input CSV.")
    ap.add_argument("source", help="Blogger/Atom feed URL, sitemap URL, "
                    "input CSV path/URL (columns: title,url,image,board), "
                    "or a local file of any of those")
    ap.add_argument("-o", "--output", default="pinterest-bulk.csv",
                    help="output CSV path (split into -1, -2... past 200 rows)")
    ap.add_argument("--board", default="Recipes",
                    help="default Pinterest board name")
    ap.add_argument("--board-map", default="",
                    help="'Label=Board;Label2=Board2' — first matching "
                         "post label wins")
    ap.add_argument("--start-date", default=(date.today() + timedelta(days=1)).isoformat(),
                    help="first publish date, YYYY-MM-DD (default: tomorrow)")
    ap.add_argument("--per-day", type=int, default=2,
                    help="Pins scheduled per day (default: 2)")
    ap.add_argument("--times", default="15:00,23:00",
                    help="comma-separated UTC publish times, cycled per day "
                         "(default: 15:00,23:00)")
    ap.add_argument("--pins-per-post", type=int, default=1,
                    help="fresh Pins per post, each with a varied "
                         "title/description (default: 1)")
    ap.add_argument("--title-template", action="append", dest="title_templates",
                    help="repeatable; placeholders {title} {short_title}")
    ap.add_argument("--description-template", action="append",
                    dest="description_templates",
                    help="repeatable; placeholders {title} {short_title} "
                         "{short_title_lower} {labels}")
    args = ap.parse_args(argv)

    if args.per_day < 1 or args.pins_per_post < 1:
        ap.error("--per-day and --pins-per-post must be at least 1")
    start = date.fromisoformat(args.start_date)
    times = [time.fromisoformat(t.strip()) for t in args.times.split(",") if t.strip()]
    if not times:
        ap.error("--times needs at least one HH:MM time")

    posts = load_posts(args.source)
    rows, problems = build_rows(
        posts,
        default_board=args.board,
        board_map=parse_board_map(args.board_map),
        start=start,
        per_day=args.per_day,
        times=times,
        title_templates=args.title_templates or DEFAULT_TITLE_TEMPLATES,
        description_templates=args.description_templates or DEFAULT_DESCRIPTION_TEMPLATES,
        pins_per_post=args.pins_per_post,
    )
    problems += validate_rows(rows)
    for problem in problems:
        print(f"warning: {problem}", file=sys.stderr)
    if not rows:
        print("error: no Pins produced — check the source has posts with "
              "public image URLs", file=sys.stderr)
        return 1
    paths = write_csvs(rows, Path(args.output))
    for path in paths:
        print(f"wrote {path}")
    print(f"{len(rows)} Pins scheduled {rows[0].publish_date} .. "
          f"{rows[-1].publish_date} (UTC)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
