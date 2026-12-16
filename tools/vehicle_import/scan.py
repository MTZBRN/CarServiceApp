"""Offline vehicle document experiment. Results are candidates only."""
import argparse
import io
import json
import os
import re
import subprocess
import sys
import unicodedata
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageOps

LABELS = {
    "licensePlate": r"A|Rendszam",
    "make": r"D[. ]?1|Gyartmany|Marka",
    "type": r"D[. ]?2|Tipus",
    "model": r"D[. ]?3|Kereskedelmi (?:nev|megnevezes)",
    "vin": r"E|Alvazszam",
    "engineIdentifier": r"P[. ]?5|Motorkod|Motorszam",
    "firstRegistration": r"B|Elso forgalomba helyezes(?: datuma)?",
    "technicalExamExpiry": r"Muszaki (?:vizsga )?ervenyesseg(?:e)?",
    "capacityCm3": r"P[. ]?1|Hengerurtartalom",
    "powerKw": r"P[. ]?2|Teljesitmeny",
    "fuel": r"P[. ]?3|Hajtoanyag|Uzemanyag",
}
MARK = re.compile(r"(?:^|(?<=\s))\(?(" + "|".join(
    f"(?P<{key}>{pattern})" for key, pattern in LABELS.items()
) + r")\)?(?:\s*[:=]\s*|\s+|$)", re.I)


def validate(key, value):
    if key in ("firstRegistration", "technicalExamExpiry"):
        for fmt in ("%Y.%m.%d", "%Y-%m-%d", "%d.%m.%Y", "%Y/%m/%d"):
            try:
                return datetime.strptime(value.replace(" ", "").rstrip("."), fmt).date().isoformat()
            except ValueError:
                pass
        return None
    if key in ("capacityCm3", "powerKw"):
        match = re.fullmatch(r"(\d{1,5}(?:[.,]\d+)?)\s*(?:cm[³3]|kw)?", value, re.I)
        return match[1].replace(",", ".") if match else None
    if key in ("licensePlate", "vin"):
        code = re.sub(r"[\s-]", "", value.upper())
        pattern = r"[A-HJ-NPR-Z0-9]{17}" if key == "vin" else r"[A-Z]{3,4}\d{3}"
        if re.fullmatch(pattern, code):
            return code if key == "vin" else value.upper()
        return None
    return value if re.fullmatch(r"[\w][\w .+/-]{0,39}", value) else None


def parse(texts):
    fields, rejected = {}, set()
    for text in texts:
        for line in text.splitlines():
            line = unicodedata.normalize("NFC", line)
            folded = "".join(c for c in unicodedata.normalize("NFD", line)
                             if not unicodedata.combining(c))
            # Do not read a standalone A/B/E in the middle of a name as a field.
            marks = [m for m in MARK.finditer(folded)
                     if not folded[:m.start()].strip() or
                     folded[:m.start()].endswith(("  ", "\t")) or
                     ":" in m[0] or "=" in m[0] or m[0].startswith("(")]
            for i, mark in enumerate(marks):
                key = next(k for k in LABELS if mark[k])
                end = marks[i+1].start() if i+1 < len(marks) else len(line)
                raw = line[mark.end():end].strip(" \t|;")
                if not raw:
                    continue
                value = validate(key, raw)
                if value is None:
                    rejected.add(key)
                else:
                    fields.setdefault(key, set()).add(value)
    return {"reviewRequired": True,
            "candidates": {k: sorted(v) for k, v in fields.items()},
            "conflicts": sorted(k for k, v in fields.items() if len(v) > 1),
            "invalid": sorted(rejected)}


def run(args, data):
    return subprocess.run(args, input=data, capture_output=True, check=True,
                          timeout=25, env={**os.environ, "OMP_THREAD_LIMIT": "1"}).stdout


def deskew(gray):
    # Maximise contrast between horizontal text rows and the gaps between them.
    small = gray.copy()
    small.thumbnail((650, 650))
    ink = small.point(lambda pixel: 255 if pixel < 120 else 0)

    def score(angle):
        rows = ink.rotate(angle).resize((1, ink.height), Image.Resampling.BOX).tobytes()
        return sum((a-b)**2 for a, b in zip(rows, rows[1:]))

    straight = score(0)
    best = max(range(-8, 9), key=score)
    if not best or score(best) <= straight * 1.25:
        return gray
    return gray.rotate(best, Image.Resampling.BICUBIC, expand=True, fillcolor=255)


def ocr(data, lang, psm):
    with Image.open(io.BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as img:
        if img.width * img.height > 24000000:
            raise ValueError()
        gray = ImageOps.exif_transpose(img).convert("L")
        gray.thumbnail((2800, 2800))
        buf = io.BytesIO()
        deskew(ImageOps.autocontrast(gray)).save(buf, "PNG")
    return run(["tesseract", "stdin", "stdout", "-l", lang, "--psm", str(psm)],
               buf.getvalue()).decode("utf8")


def extract(data, lang="eng", psm=6):
    if not data.startswith(b"%PDF-"):
        return [("photo", ocr(data, lang, psm))]
    info = run(["pdfinfo", "-"], data)
    pages = int(re.search(rb"(?m)^Pages:\s+(\d+)", info)[1])
    if not 1 <= pages <= 4:
        raise ValueError()
    result = []
    for n in range(1, pages + 1):
        page = ["-f", str(n), "-l", str(n)]
        text = run(["pdftotext", *page, "-layout", "-", "-"], data).decode()
        if parse([text])["candidates"]:
            result.append(("pdf-text", text))
        else:
            image = run(["pdftoppm", *page, "-scale-to", "2500", "-singlefile", "-png", "-"], data)
            result.append(("pdf-ocr", ocr(image, lang, psm)))
    return result


def inspect_files(documents, lang="eng", psm=6):
    from registration import anchor, review
    pages = []
    results = []
    for data in documents:
        if not data.startswith(b"%PDF-"):
            with Image.open(io.BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as img:
                if img.width * img.height > 24000000:
                    raise ValueError()
                layout = anchor(ImageOps.exif_transpose(img))
            if layout:
                results.append(("hu-front", review(layout, run, lang, validate)))
                continue
        pages.extend(extract(data, lang, psm))
    combined = parse(t for _, t in pages)
    manual = set()
    for source, result in results:
        manual.update(result["manualCheck"])
        for key, values in result["candidates"].items():
            old = combined["candidates"].get(key, [])
            combined["candidates"][key] = sorted(set(old + values))
    combined["conflicts"] = sorted(k for k, v in combined["candidates"].items() if len(v) > 1)
    combined["manualCheck"] = sorted(manual.union(combined["invalid"], combined["conflicts"]))
    combined["sources"] = [s for s, _ in results + pages]
    return combined


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("files", nargs="+", type=Path)
    cli.add_argument("--lang", choices=["eng", "hun", "hun+eng"], default="eng")
    cli.add_argument("--psm", type=int, choices=[6, 11], default=6)
    args = cli.parse_args()
    try:
        documents = []
        if len(args.files) > 2:
            raise ValueError()
        for path in args.files:
            with path.open("rb") as f:
                data = f.read(12_000_001)
            if len(data) > 12_000_000:
                raise ValueError()
            documents.append(data)
        print(json.dumps(inspect_files(documents, args.lang, args.psm),
                         indent=2, ensure_ascii=False))
    except (ValueError, OSError, subprocess.SubprocessError, TypeError, Image.DecompressionBombError):
        sys.exit("Beolvasási hiba. Ellenőrizd a formátumot, méretet és a telepített eszközöket.")
