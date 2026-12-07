"""`python -m scriba.datagen --seed 42 --n 400 --out data/synthetic`"""

import argparse
from pathlib import Path

from scriba.datagen.build import build


def main() -> None:
    p = argparse.ArgumentParser(description="Build the synthetic invoice dataset.")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--n", type=int, default=400)
    p.add_argument("--out", type=Path, default=Path("data/synthetic"))
    a = p.parse_args()
    manifest = build(a.out, a.seed, a.n)
    print(f"wrote {manifest}")


if __name__ == "__main__":
    main()
