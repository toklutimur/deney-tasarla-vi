"""Build ``ff_table.json``: minimum-aberration generators computed offline.

Usage: python -m doe.design.gen_ff_table [--time-limit 20] [--max-runs 128] [--max-k 15] [--out PATH]

For every run size 2^b (b = 3..log2(max_runs)) and every k = b+1..min(2^b - 1, max_k),
run the branch-and-bound search with the given per-entry wall-clock limit. Entries whose
search finished are marked ``"proven": true`` (minimum aberration within this search).
Entries that hit the limit keep the best generators found so far and are marked
``"proven": false`` ("best found, not proven minimum aberration"). Sizes outside the
range fall back to the time-limited runtime search.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from doe.design.factorial import LETTERS, TABLE_PATH, search_min_aberration, word_length_pattern, word_string


def build(time_limit: float, max_runs: int, max_k: int, log=print) -> dict:
    entries = {}
    b = 3
    while (1 << b) <= max_runs:
        for k in range(b + 1, min((1 << b) - 1, max_k) + 1):
            p = k - b
            t0 = time.monotonic()
            words, verified = search_min_aberration(k, p, time_limit)
            dt = time.monotonic() - t0
            key = f"{k}-{p}"
            full = [w | (1 << (b + j)) for j, w in enumerate(words)]
            wlp = word_length_pattern(full, k)
            entries[key] = {
                "k": k, "p": p, "runs": 1 << b, "words": list(words),
                "generators": [f"{LETTERS[b + j]}={word_string(w)}" for j, w in enumerate(words)],
                "resolution": next(i + 1 for i, c in enumerate(wlp) if c),
                "wlp": wlp, "seconds": round(dt, 3), "proven": bool(verified),
            }
            log(f"{key}: resolution {entries[key]['resolution']} in {dt:.2f} s"
                f"{'' if verified else ' (limit hit: best found, not proven)'}")
        b += 1
    return {"generated_by": "python -m doe.design.gen_ff_table", "time_limit_s": time_limit,
            "max_runs": max_runs, "max_k": max_k, "entries": entries,
            "not_proven": [k for k, e in entries.items() if not e["proven"]]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m doe.design.gen_ff_table")
    ap.add_argument("--time-limit", type=float, default=20.0)
    ap.add_argument("--max-runs", type=int, default=128)
    ap.add_argument("--max-k", type=int, default=15)
    ap.add_argument("--out", default=str(TABLE_PATH))
    a = ap.parse_args(argv)
    table = build(a.time_limit, a.max_runs, a.max_k, log=lambda m: print(m, flush=True))
    Path(a.out).write_text(json.dumps(table, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {len(table['entries'])} entries ({len(table['not_proven'])} not proven) -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
