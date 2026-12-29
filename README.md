# pinterest-bulk-csv

Turn your existing blog posts into a **Pinterest bulk-upload CSV** — for free,
with no third-party service, no API key, and no password.

Pinterest business accounts already include bulk Pin creation:
**Settings → Import content → Upload .csv file**. One file can hold up to
**200 Pins**, and a future *Publish date* schedules each Pin. Paid "bulk Pin"
tools mostly just build this CSV for you. This script does the same job
locally, in the open.

## What it does

- Reads a **Blogger/Atom feed** (JSON or XML), a **sitemap** (with image
  entries), or a simple **input CSV** (`title,url,image,board`).
- Writes a Pinterest-ready CSV with exactly these columns:
  `Title, Media URL, Pinterest board, Description, Link, Publish date, Keywords`
- **Schedules** Pins across days (`--start-date`, `--per-day`, `--times` in UTC).
- **Varies titles/descriptions** with rotating templates, so repeat Pins for
  the same post are fresh, not identical copies.
- Maps post labels to boards (`--board-map "Label=Board;Label2=Board2"`).
- Upgrades tiny Blogger feed thumbnails (`/s72-c/`) to full-size images.
- Validates Pinterest's limits: Title ≤ 100 chars, Description ≤ 500 chars,
  Media URL must be a public http(s) image link. Dedupes by link + title.
- Splits output at 200 rows per file (`out-1.csv`, `out-2.csv`, ...).

Python 3.9+, standard library only — nothing to install.

## Quick start

From a Blogger feed:

```bash
python3 pinterest_bulk_csv.py \
  "https://yourblog.blogspot.com/feeds/posts/default?max-results=500&alt=json" \
  --board "Christmas Baking" \
  --board-map "Holiday Appetizers=Holiday Appetizers;Christmas Drinks=Christmas Drinks" \
  --start-date 2027-01-04 --per-day 2 --times 23:00,02:00 \
  -o pinterest-bulk.csv
```

From your own spreadsheet (see `examples/posts.csv`):

```bash
python3 pinterest_bulk_csv.py examples/posts.csv -o pinterest-bulk.csv
```

Two fresh Pins per post, spread over more days:

```bash
python3 pinterest_bulk_csv.py <feed-url> --pins-per-post 2 --per-day 3
```

Custom wording (repeatable; placeholders `{title}`, `{short_title}`,
`{short_title_lower}`, `{labels}` — `{short_title}` is the part before a
colon in long post titles):

```bash
python3 pinterest_bulk_csv.py <feed-url> \
  --title-template "Save This: {short_title}" \
  --title-template "{short_title} | Easy Recipe to Save"
```

Run `python3 pinterest_bulk_csv.py --help` for all options. Publish times
are **UTC**; `23:00,02:00` lands in the US evening (6–9 pm Eastern).

## Importing into Pinterest

1. Use a **Pinterest business account** on desktop.
2. Open the menu (top right) → **Settings** → **Import content**.
3. Next to **Upload .csv or .txt file**, click **Upload** and choose the CSV.
4. Pinterest emails a confirmation; scheduled Pins appear on their dates.

Notes:

- **Media URL must be publicly reachable** — Pinterest fetches the image
  from that link. Images on your blog/CDN work; files on your laptop do not.
- A board name that does not exist yet is created for you — check spelling.
- Rows with a blank Publish date publish immediately; this tool always
  writes a date.

## Don't be spammy

Bulk upload is an official Pinterest feature, but flooding an account with
identical Pins hurts reach and can look like spam. Keep it fresh:

- Give every Pin its own title and description (the templates help).
- Space Pins out — 2–3 a day is plenty for most blogs.
- Prefer new images for repeat Pins of the same post when you can.
- Link every Pin to a real, relevant page.

## Tests

```bash
python3 -m unittest discover -s tests
```

## License

MIT — see [LICENSE](LICENSE).
