"""End-to-end example: design -> fake responses -> fit -> optimize.

Usage: python examples/run_example.py [output_dir]
(default: a fresh temporary directory, printed at the end)
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def run(*args: str) -> None:
    print("$ python " + " ".join(args), flush=True)
    subprocess.run([sys.executable, *args], check=True, cwd=ROOT)


def main(argv: list[str]) -> int:
    out = Path(argv[0]) if argv else Path(tempfile.mkdtemp(prefix="doe-example-"))
    out.mkdir(parents=True, exist_ok=True)
    run("-m", "doe", "design", "--config", str(HERE / "design.json"), "--out", str(out / "design.csv"),
        "--info", str(out / "design_info.json"))
    run(str(HERE / "make_responses.py"), str(HERE / "design.json"), str(out / "design.csv"),
        str(out / "responses.csv"))
    run("-m", "doe", "fit", "--config", str(HERE / "fit.json"), "--data", str(out / "responses.csv"),
        "--out", str(out / "model.json"))
    run("-m", "doe", "optimize", "--model", str(out / "model.json"), "--config", str(HERE / "optimize.json"),
        "--out", str(out / "result.json"))
    print(f"outputs in {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
