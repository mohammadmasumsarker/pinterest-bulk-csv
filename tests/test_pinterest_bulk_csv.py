import csv
import json
import sys
import tempfile
import unittest
from datetime import date, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pinterest_bulk_csv as tool


def sample_post(**kw):
    base = dict(
        title="Blueberry Muffins: Bakery-Style, With a Crumb Top",
        url="https://example.com/blueberry-muffins",
        image="https://cdn.example.com/images/blueberry-muffins.jpg",
        labels=["Baking", "Breakfast"],
    )
    base.update(kw)
    return tool.Post(**base)


def build(posts, **kw):
    defaults = dict(
        default_board="Recipes",
        board_map=[],
        start=date(2027, 1, 4),
        per_day=2,
        times=[time(23, 0), time(2, 0)],
        title_templates=tool.DEFAULT_TITLE_TEMPLATES,
        description_templates=tool.DEFAULT_DESCRIPTION_TEMPLATES,
    )
    defaults.update(kw)
    return tool.build_rows(posts, **defaults)


class TestParsing(unittest.TestCase):
    def test_blogger_json_and_thumbnail_upgrade(self):
        feed = {"feed": {"entry": [{
            "title": {"$t": "Lemon Tart: Bright and Simple"},
            "link": [{"rel": "alternate", "href": "https://example.com/lemon-tart"}],
            "media$thumbnail": {"url": "https://blogger.googleusercontent.com/img/x/s72-c/tart.jpg"},
            "category": [{"term": "Desserts"}],
        }]}}
        posts = tool.parse_blogger_json(json.dumps(feed).encode())
        self.assertEqual(len(posts), 1)
        self.assertIn("/w1280-h1920/", posts[0].image)
        self.assertEqual(posts[0].labels, ["Desserts"])

    def test_input_csv(self):
        raw = (b"title,url,image,board\n"
               b"Tomato Soup,https://example.com/soup,"
               b"https://cdn.example.com/soup.jpg,Winter Comfort\n")
        posts = tool.parse_input_csv(raw)
        rows, problems = build(posts)
        self.assertEqual(problems, [])
        self.assertEqual(rows[0].board, "Winter Comfort")

    def test_sitemap(self):
        raw = b"""<?xml version="1.0"?>
        <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
                xmlns:image="http://www.google.com/schemas/sitemap-image/1.1">
          <url><loc>https://example.com/apple-pie</loc>
            <image:image><image:loc>https://cdn.example.com/pie.jpg</image:loc></image:image>
          </url>
        </urlset>"""
        posts = tool.parse_xml(raw)
        self.assertEqual(posts[0].title, "Apple Pie")
        self.assertEqual(posts[0].image, "https://cdn.example.com/pie.jpg")


class TestRows(unittest.TestCase):
    def test_limits_and_short_title(self):
        rows, _ = build([sample_post(title="A" * 80 + ": " + "B" * 80)])
        self.assertLessEqual(len(rows[0].title), 100)
        self.assertLessEqual(len(rows[0].description), 500)

    def test_board_map_first_match_wins(self):
        rows, _ = build(
            [sample_post(labels=["Breakfast", "Baking"])],
            board_map=tool.parse_board_map("Baking=Winter Baking;Breakfast=Brunch"))
        self.assertEqual(rows[0].board, "Winter Baking")

    def test_schedule_wraps_past_midnight_ascending(self):
        posts = [sample_post(url=f"https://example.com/p{i}") for i in range(5)]
        rows, _ = build(posts)
        dates = [r.publish_date for r in rows]
        self.assertEqual(dates, sorted(dates))
        self.assertEqual(dates[0], "2027-01-04T23:00:00")
        self.assertEqual(dates[1], "2027-01-05T02:00:00")

    def test_dedupe_and_variants(self):
        rows, problems = build([sample_post(), sample_post()])
        self.assertEqual(len(rows), 1)
        self.assertTrue(any("duplicate" in p for p in problems))
        rows, _ = build([sample_post()], pins_per_post=3)
        self.assertEqual(len({r.title for r in rows}), 3)

    def test_rejects_non_public_image(self):
        rows, problems = build([sample_post(image="http://localhost/x.jpg")])
        self.assertEqual(rows, [])
        self.assertTrue(problems)


class TestWrite(unittest.TestCase):
    def test_split_at_200_and_columns(self):
        posts = [sample_post(url=f"https://example.com/p{i}",
                             title=f"Recipe {i}") for i in range(205)]
        rows, _ = build(posts, per_day=10,
                        times=[time(h, 0) for h in range(0, 24, 2)])
        with tempfile.TemporaryDirectory() as tmp:
            paths = tool.write_csvs(rows, Path(tmp) / "out.csv")
            self.assertEqual([p.name for p in paths], ["out-1.csv", "out-2.csv"])
            with paths[0].open(newline="", encoding="utf-8") as fh:
                read = list(csv.reader(fh))
            self.assertEqual(read[0], tool.COLUMNS)
            self.assertEqual(len(read), 201)


if __name__ == "__main__":
    unittest.main()
