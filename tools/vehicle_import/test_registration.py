import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

from registration import FIELDS, anchor, review
from scan import validate, inspect_files
from test_scan import pdf


class FrontTests(unittest.TestCase):
    def test_stack(self):
        image = Image.new("RGB", (1000, 1700), "white")
        self.assertIsNone(anchor(image))
        draw = ImageDraw.Draw(image)
        for i in range(7):
            top = 260 + 40*i
            draw.rectangle((180, top, 210 if i < 2 else 240, top+32), fill="#802020")
        self.assertIsNotNone(anchor(image))

    def test_votes(self):
        rows = [dict.fromkeys(FIELDS, "") for _ in range(3)]
        rows[0].update(year="2016", licensePlate="AAA123", powerKw="BS")
        rows[1].update(year="2016", licensePlate="AAA123", powerKw="BS")
        rows[2].update(year="2015", licensePlate="AAA124", powerKw="75")
        with patch("registration.read_rows", side_effect=rows):
            result = review(None, None, "eng", validate)
        self.assertEqual(result["candidates"], {"year": ["2016"]})
        self.assertIn("licensePlate", result["manualCheck"])
        self.assertIn("powerKw", result["manualCheck"])
        self.assertTrue(result["reviewRequired"])

    def test_pdf(self):
        self.assertEqual(inspect_files([pdf()])["sources"], ["pdf-text"])

    def test_grayscale_grid(self):
        image = Image.new("L", (1000, 1500), 245)
        draw = ImageDraw.Draw(image)
        for i in range(7):
            top = 140 + 35*i
            draw.rectangle((180, top, 204 if i < 2 else 228, top+27), fill=70)
        self.assertIsNone(anchor(image))
        for x in (369, 558):
            draw.rectangle((x, 315, x+48, 342), fill=70)
        self.assertEqual(len(anchor(image)), 8)

    def test_grid_conflict_and_missing_model(self):
        rows = [dict.fromkeys(FIELDS, "") for _ in range(4)]
        for row in rows:
            row.update(capacityCm3="1800", year="2010", firstRegistration="2011.02.01.",
                       engineIdentifier="TEST1234", powerKw="70 KW")
        rows[0]["capacityCm3"] = "1600"
        layout = (Image.new("L", (1000, 1500)), 1, 2, 3, 4, 5, 6, 7)
        with patch("registration.read_rows", side_effect=rows):
            result = review(layout, None, "eng", validate)
        self.assertEqual(result["candidates"], {"year": ["2010"], "powerKw": ["70"],
                                                "firstRegistration": ["2011-02-01"]})
        for key in ("model", "capacityCm3", "vin", "engineIdentifier"):
            self.assertIn(key, result["manualCheck"])
