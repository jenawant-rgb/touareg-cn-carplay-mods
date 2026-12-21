"""Rebuild offline card fonts: python3 embed_fonts.py /path/to/google/fonts/ofl
Requires fonttools 4.69.1 and brotli 1.2.1. No build step for preview users.
"""
import base64
import hashlib
import io
from pathlib import Path
import re
import sys

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

SOURCES = {
    "DashLabels": "notosanssc/NotoSansSC[wght].ttf",
    "DashStandard": "barlowsemicondensed/BarlowSemiCondensed-Bold.ttf",
    "DashSport": "barlowcondensed/BarlowCondensed-Bold.ttf",
    "DashSimple": "inter/Inter[opsz,wght].ttf",
}


def encode(path, family, chars):
    font = TTFont(path, recalcTimestamp=False)
    missing = set(chars) - set(map(chr, font.getBestCmap()))
    if missing:
        raise ValueError(f"{path} missing {missing}")
    options = subset.Options()
    options.layout_features = []
    cutter = subset.Subsetter(options)
    cutter.populate(text=chars)
    cutter.subset(font)
    if "fvar" in font:
        axes = {a.axisTag: a.defaultValue for a in font["fvar"].axes}
        axes["wght"] = 700
        instantiateVariableFont(font, axes, inplace=True)
    # Match the fixed digit advances in the bitmap renderer.
    widths = font["hmtx"].metrics
    digits = [font.getBestCmap()[ord(d)] for d in "0123456789"]
    cell = max(widths[d][0] for d in digits)
    for d in digits:
        advance, left = widths[d]
        shift = (cell - advance) // 2
        if shift:
            glyph = font["glyf"][d]
            glyph.coordinates.translate((shift, 0))
        widths[d] = (cell, left + shift)
    for record in font["name"].names:
        name = {1: family, 2: "Bold", 3: family + "-Bold",
                4: family + " Bold", 6: family + "-Bold"}.get(record.nameID)
        if name:
            record.string = name.encode(record.getEncoding())
    font.flavor = "woff2"
    buffer = io.BytesIO()
    font.save(buffer)
    return base64.b64encode(buffer.getvalue()).decode()


def main(root):
    page = Path(__file__).with_name("index.html")
    html = page.read_text(encoding="utf8")
    items = html.split("const ITEMS = {", 1)[1].split("};", 1)[0]
    labels, units = zip(*re.findall(r'\["([^"]+)", "([^"]*)",', items))
    values = "0123456789.-+:!·ABCDEFGHIJKLMNOPQRSTUVWXYZ% " + "".join(units)
    rules, credits = [], []
    license_text = None
    for family, source in SOURCES.items():
        path = root / source
        copyright_line, terms = path.with_name("OFL.txt").read_text().split("\n", 1)
        terms = terms.replace("http://scripts.sil.org", "https://scripts.sil.org")
        terms = "\n".join(line.rstrip() for line in terms.strip().splitlines())
        if license_text is not None and terms != license_text:
            raise ValueError("Review different license terms for " + source)
        license_text = terms
        credits.append(f"{source} (SHA256 {hashlib.sha256(path.read_bytes()).hexdigest()})\n{copyright_line}")
        data = encode(path, family, "".join(labels) + values if family == "DashLabels" else values)
        rules.append(f"@font-face{{font-family:{family};font-weight:700;src:url(data:font/woff2;base64,{data}) format('woff2')}}")
    start, end = "/* BEGIN DASH FONTS", "/* END DASH FONTS */"
    block = "\n".join([start, "Subsets from https://github.com/google/fonts/tree/main/ofl",
                       *credits, license_text, "*/", *rules, end])
    before, after = html.split(start)[0], html.split(end)[1]
    page.write_text(before + block + after, encoding="utf8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
