"""Experimental front layout with a vertical stack of burgundy A..P.5 labels."""
import io
import re
from collections import Counter
from statistics import median

import numpy as np
from PIL import Image, ImageOps
from scipy import ndimage


def anchor(image):
    scale = 1000 / image.width
    if not 1.15 <= image.height / image.width <= 2.5:
        return
    rgb = image.resize((1000, round(image.height * scale))).convert("RGB")
    r, g, b = np.asarray(rgb, dtype=np.float32).transpose(2, 0, 1)
    mask = (r > g * 1.35) & (g < 110) & (r > b * 1.25)
    objects = ndimage.find_objects(ndimage.label(ndimage.binary_closing(mask, iterations=3))[0])
    boxes = [(x.start, (y.start+y.stop)/2, x.stop-x.start, y.stop-y.start)
             for y, x in objects if 20 < x.stop-x.start < 110 and 18 < y.stop-y.start < 65]
    for x, y, width, height in boxes:
        if x > 430 or width < height * 1.4:
            continue
        rows = [p for p in boxes if abs(p[0]-x) < height*.50 and
                0 <= p[1]-y < height*5.5 and .7 < p[2]/width < 1.35]
        rows.sort(key=lambda p: p[1])
        if len(rows) < 5:
            continue
        pitch = (rows[4][1]-y)/4
        if not height*.88 < pitch < height*1.55:
            continue
        if any(abs(row[1]-y-i*pitch) > .16*pitch for i, row in enumerate(rows[:5])):
            continue
        if not all(any(abs(px-x) < .4*pitch and abs(py-y+i*pitch) < .25*pitch
                       and .28 < w/width < .78 for px, py, w, h in boxes) for i in [1, 2]):
            continue
        return rgb, median(p[0] for p in rows[:5]), y, pitch


# Positions in row spacings relative to D.1. No owner or address regions.
FIELDS = {
    "licensePlate": (.76, -2, 4), "firstRegistration": (.76, -1, 5),
    "make": (1.49, 0, 5.4), "type": (1.49, 1, 5.4), "model": (1.49, 2, 5.4),
    "capacityCm3": (1.54, 3, 3.13), "engineIdentifier": (1.49, 4, 8),
    "powerKw": (7.14, 3-.22, 8.03), "vin": (12.18, 2-.48, 18),
    "fuel": (13.04, 3-.48, 17), "year": (2.96, 15.18, 5),
}


def read_rows(layout, run, lang, threshold):
    image, x, y, pitch = layout
    sheet = Image.new("L", (1400, 170 * len(FIELDS)), 255)
    for i, (left, row, right) in enumerate(FIELDS.values()):
        box = (round(x+pitch*left), round(y+pitch*(row-.025)),
               round(x+pitch*right), round(y+pitch*(row+.62)))
        part = image.crop(box).convert("L")
        part = part.resize((round(part.width*164/pitch), 154), Image.Resampling.BICUBIC)
        part = ImageOps.autocontrast(part, cutoff=2)
        if threshold:
            part = part.point(lambda v: 255 if v > threshold else 0)
        sheet.paste(part, (30, i*170))

    buf = io.BytesIO()
    sheet.save(buf, "PNG")
    tsv = run(["tesseract", "stdin", "stdout", "-l", lang, "--psm", "6", "tsv"], buf.getvalue())
    values = {key: [] for key in FIELDS}
    for line in tsv.decode().splitlines()[1:]:
        cols = line.split("\t", 11)
        if len(cols) == 12 and cols[0] == "5":
            index = (int(cols[7])+int(cols[9])//2)//170
            if index < len(FIELDS):
                values[list(FIELDS)[index]].append(cols[11])
    return {k: " ".join(v).upper() for k, v in values.items()}


def review(layout, run, lang, validate):
    readings = [read_rows(layout, run, lang, level) for level in (None, 104, 144)]
    fields = {}
    for key in FIELDS:
        votes = Counter()
        for row in readings:
            value = row[key].strip(" |")
            if key == "firstRegistration":
                value = value.rstrip(",")
            if key == "year" and not re.fullmatch(r"(19|20)[0-9]{2}", value):
                continue
            if key == "engineIdentifier" and not re.fullmatch(r"[A-Z0-9-]{4,24}", value):
                continue
            value = validate(key, value)
            if value and (key != "firstRegistration" or value.startswith(("19", "20"))):
                votes[value] += 1
        # Treat conflicting identifiers more conservatively than descriptive text.
        if key in {"vin", "engineIdentifier", "licensePlate"} and len(votes) > 1:
            continue
        if votes and max(votes.values()) >= 2:
            fields[key] = [votes.most_common(1)[0][0]]
    return {"reviewRequired": True, "candidates": fields, "invalid": [], "conflicts": [],
            "manualCheck": sorted(set(FIELDS)-set(fields))}
