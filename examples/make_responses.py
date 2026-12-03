"""Fake laboratory: add simulated responses to a design CSV.

Usage: python examples/make_responses.py design.json design.csv responses.csv [seed]

The true process (coded units A = Temperature, B = Time, C = Catalyst):
    Yield    = 80 + 5A + 3B + 2C - 4A^2 - 3B^2 - 1.5AB + N(0, 0.5)
    Impurity = 1.0 + 0.6A - 0.2B + 0.3C + 0.4A^2 + N(0, 0.05)
"""

from __future__ import annotations

import csv
import json
import sys

import numpy as np


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__, file=sys.stderr)
        return 2
    cfg = json.loads(open(argv[0], encoding="utf-8").read())
    seed = int(argv[3]) if len(argv) > 3 else 7
    factors = cfg["factors"]
    with open(argv[1], newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    rng = np.random.default_rng(seed)
    for r in rows:
        a, b, c = [(float(r[f["name"]]) - (f["low"] + f["high"]) / 2) / ((f["high"] - f["low"]) / 2)
                   for f in factors]
        r["Yield"] = round(80 + 5 * a + 3 * b + 2 * c - 4 * a * a - 3 * b * b - 1.5 * a * b
                           + rng.normal(0, 0.5), 4)
        r["Impurity"] = round(1.0 + 0.6 * a - 0.2 * b + 0.3 * c + 0.4 * a * a + rng.normal(0, 0.05), 4)
    with open(argv[2], "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
