"""Transcribe the NBS census Figure 7-3, with all printed totals as checks."""
import argparse
import hashlib
from pathlib import Path

import numpy as np
from PIL import Image


SOURCE_SHA256 = "41858c6c37215b2a32dd5e9217ec96efddd4fc9d2b254abd6a2ce3780f76028c"
# Absolute pixel coordinates in the fingerprinted NBS table.
ROWS = (208, 272, 304, 336, 368, 400, 464, 496, 528, 592, 624, 656, 688,
        720, 752, 784, 848, 880, 912, 944, 976, 1008, 1072, 1104, 1136, 1168,
        1200, 1264, 1296, 1328, 1360, 1392)
# Seed digits read directly from the official image. The national row is bold.
LABELS = {
    0: {0: "124837153", 1: "71689122", 2: "53148031", 3: "470339",
        4: "266139", 5: "204200", 6: "798555", 7: "409052",
        8: "389503", 9: "5480251", 10: "3128876", 11: "2351375", 12: "1985416"},
    1: {0: "8418418", 1: "4545480", 2: "3872938", 6: "298417",
        7: "144418", 8: "153999", 9: "2162099", 10: "1198542",
        11: "963557", 12: "433979"},
    2: {0: "3534816", 1: "2022009", 2: "1512807", 3: "26102",
        4: "15010", 5: "11092", 9: "909348", 10: "520427", 11: "388921"},
    3: {0: "3155272", 1: "1764927", 2: "1390345", 3: "126089",
        4: "68591", 5: "57498", 6: "212975", 7: "107333", 8: "105642",
        12: "128026"},
}


def read_cell(pixels, row, column):
    x_offset = 73 + column * 88
    crop = (255.0 - pixels[ROWS[row]-1:ROWS[row]+11, x_offset:x_offset+87])/255.0
    # Digits are tabular and aligned to the right. Segment with the
    # pitch of the printed font, including disconnected ink in a digit.
    edges = np.rint(86 - 7.14*np.arange(10)).astype(int)[::-1]
    glyphs = []
    for left,right in zip(edges,edges[1:]):
        glyph = crop[:,left:right]
        if glyph.max() < 0.4 or (not glyphs and glyph.sum() < 5):
            if glyphs:
                raise ValueError(f"Internal blank at {row}, {column}")
            continue
        glyph = np.pad(glyph,((0,0),(1,9-glyph.shape[1])))
        glyphs.append(glyph)
    return glyphs


def classify(glyphs, targets):
    shifted = np.array([np.roll(glyphs,delta,axis=-1) for delta in (-1,0,1)])
    errors = ((shifted[:, :, None] - targets[None, None])**2).sum(axis=(-2,-1)).min(axis=0)
    return errors


def extract(path):
    if hashlib.sha256(path.read_bytes()).hexdigest() != SOURCE_SHA256:
        raise ValueError("Source digest differs from the inspected NBS table")
    pixels = np.asarray(Image.open(path).convert("L"))
    assert pixels.shape == (1504, 8574)
    np.testing.assert_array_equal(np.flatnonzero(pixels[146]<65),72+88*np.arange(96))
    candidates = [[read_cell(pixels,row,col) for col in range(96)] for row in range(32)]
    cells = np.zeros((32,96),dtype=np.int64)
    errors = {}
    for font, actual_rows in enumerate((range(1),range(1,32))):
        templates, digits = [], []
        for row in actual_rows:
            for col, text in LABELS.get(row,{}).items():
                glyphs = candidates[row][col]
                if len(glyphs)!=len(text):
                    raise ValueError((row,col,text,len(glyphs)))
                templates.extend(glyphs)
                digits.extend(text)
        targets = np.array(templates)
        for row in actual_rows:
            for col, glyphs in enumerate(candidates[row]):
                if glyphs:
                    distance = classify(np.array(glyphs),targets)
                    positions = distance.argmin(axis=1)
                    number = "".join(digits[i] for i in positions)
                    cells[row,col] = int(number)
                    errors[row,col] = float(distance.min(axis=1).max())
    return cells.reshape(32,32,3), errors


def checks(values):
    totals = values[:,:,0]
    gaps = {
        "sex_addition": (totals-values[:,:,1:].sum(axis=2)),
        "destination_totals": values[1:,0]-values[1:,1:].sum(axis=1),
        "origin_totals": values[0,1:]-values[1:,1:].sum(axis=0),
        "national_totals_by_origin": values[0,0]-values[0,1:].sum(axis=0),
        "national_totals_by_destination": values[0,0]-values[1:,0].sum(axis=0),
    }
    for kind, gap in gaps.items():
        locations = np.argwhere(gap)
        print(kind,len(locations),[(ijk.tolist(),int(gap[tuple(ijk)])) for ijk in locations[:20]])
    if np.any(np.diag(totals[1:,1:])):
        raise ValueError("The cross-provincial table has a nonzero domestic diagonal")
    return not any(np.any(gap) for gap in gaps.values())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source",type=Path)
    cli.add_argument("--output",type=Path)
    args = cli.parse_args()
    values, errors = extract(args.source)
    print("National subtotal",values[0,0].tolist())
    print("Largest glyph distances",sorted(errors.items(),key=lambda x:-x[1])[:15])
    if checks(values) and args.output:
        with args.output.open("xb") as stream:
            np.save(stream,values,allow_pickle=False)
    elif args.output:
        raise SystemExit("Printed arithmetic checks did not reconcile")
