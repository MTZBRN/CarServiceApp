import io
import resource
import time
import unittest

from PIL import Image, ImageDraw, ImageFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.utils import ImageReader
from scan import parse, extract

LINES = ["A: ABC-123", "D.1: TESZT", "D.3: MINTA", "E: TEST1234567890123",
         "P.5: XYZ123", "P.1: 1598", "P.2: 85", "B: 2019.05.06."]
EXPECTED = dict(licensePlate="ABC-123", make="TESZT", model="MINTA",
                vin="TEST1234567890123", engineIdentifier="XYZ123",
                capacityCm3="1598", powerKw="85", firstRegistration="2019-05-06")


def photo(angle=0):
    img = Image.new("RGB", (1350, 900), "white")
    font = ImageFont.truetype("DejaVuSans.ttf", 46)
    draw = ImageDraw.Draw(img)
    for i, line in enumerate(LINES):
        draw.text((100, 50+i*100), line, font=font, fill="black")
    buf = io.BytesIO()
    img.rotate(angle, fillcolor="white", expand=True).save(buf, "JPEG", quality=80)
    return buf.getvalue()


def pdf(scanned=False):
    buf = io.BytesIO()
    doc = Canvas(buf, pagesize=(675, 450))
    if scanned:
        doc.drawImage(ImageReader(io.BytesIO(photo())), 0, 0, 675, 450)
    else:
        doc.setFont("Helvetica", 20)
        for i, line in enumerate(LINES):
            doc.drawString(50, 400-i*50, line)
    doc.save()
    return buf.getvalue()


class Tests(unittest.TestCase):
    def test_conflict(self):
        r = parse(["A: ABC123", "A: ABC124"])
        self.assertEqual(r["conflicts"], ["licensePlate"])
        self.assertTrue(r["reviewRequired"])

    def test_invalid(self):
        r = parse(["E: SHORT\nB: 2026.02.29.\nA: ?"])
        self.assertEqual(r["invalid"], ["firstRegistration", "licensePlate", "vin"])

    def test_hungarian(self):
        r = parse(["Rendszám: AA BB-123   Gyártmány: TESZT\nMotorkód: XYZ\n"
                   "C.1.1 Minta Béla\nMűszaki érvényesség: 2027. 05. 06."])
        self.assertEqual(r["candidates"], dict(licensePlate=["AA BB-123"], make=["TESZT"],
                         engineIdentifier=["XYZ"], technicalExamExpiry=["2027-05-06"]))

    def test_two_sides(self):
        r = parse(["\n".join(LINES[:4]), "\n".join(LINES[4:])])
        self.assertEqual(r["candidates"], {k: [v] for k, v in EXPECTED.items()})

    def test_model(self):
        self.assertEqual(parse(["D.3: ASTRA A SPORT"])["candidates"], {"model": ["ASTRA A SPORT"]})

    def test_tilt(self):
        result = parse(t for _, t in extract(photo(5)))
        self.assertEqual(result["candidates"].get("vin"), [EXPECTED["vin"]])

    def test_routes(self):
        for name, data in [("pdf-text", pdf()), ("photo", photo()), ("pdf-ocr", pdf(True))]:
            with self.subTest(name=name):
                [(route, text)] = extract(data)
                self.assertEqual(route, name)
                self.assertIn("licensePlate", parse([text])["candidates"])


if __name__ == "__main__":
    for name, data in [("PDF", pdf()), ("JPEG", photo()), ("JPEG 5deg", photo(5)),
                       ("scan PDF", pdf(True))]:
        for mode in ([6] if name == "PDF" else [6, 11]):
            start = time.monotonic()
            fields = parse(t for _, t in extract(data, psm=mode))["candidates"]
            missed = [k for k, v in EXPECTED.items() if fields.get(k) != [v]]
            print(name, mode, f"{len(EXPECTED)-len(missed)}/{len(EXPECTED)}",
                  round(time.monotonic()-start, 3), "s", missed)
    print("Child peak KiB (Linux)", resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)
