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
