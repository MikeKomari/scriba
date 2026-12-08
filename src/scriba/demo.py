"""`python -m scriba.demo`: load a sample batch through the API (used by `make demo`).

Generates synthetic invoices (never real documents), loads their vendor list, uploads them,
then waits until every one has left `processing`. Prints statuses only, never document content.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

import httpx

from scriba.datagen.build import build


def main() -> None:
    p = argparse.ArgumentParser(description="Upload a sample batch of synthetic invoices.")
    p.add_argument("--api", default=os.environ.get("SCRIBA_API_URL", "http://127.0.0.1:8000"))
    p.add_argument("--n", type=int, default=12)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--timeout", type=int, default=900, help="seconds to wait for processing")
    a = p.parse_args()
    token = os.environ.get("API_TOKEN", "")
    if not token:
        sys.exit("API_TOKEN is not set")
    http = httpx.Client(base_url=a.api, headers={"Authorization": f"Bearer {token}"}, timeout=60)

    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        print(f"generating {a.n} synthetic invoices (seed {a.seed})", flush=True)
        manifest = build(out, a.seed, a.n)
        r = http.put(
            "/v1/vendors",
            content=(out / "vendors.csv").read_bytes(),
            headers={"Content-Type": "text/csv"},
        )
        r.raise_for_status()
        print(f"vendor list: {r.json()['count']} vendors", flush=True)
        ids: list[str] = []
        for line in manifest.read_text(encoding="utf-8").splitlines():
            pdf = out / json.loads(line)["pdf"]
            r = http.post("/v1/documents", files={"file": (pdf.name, pdf.read_bytes())})
            if r.status_code not in (200, 201):
                sys.exit(f"upload of {pdf.name} failed: {r.status_code} {r.text[:200]}")
            ids.append(r.json()["id"])
            print(f"uploaded {pdf.name} ({'new' if r.status_code == 201 else 'already there'})")

    deadline = time.monotonic() + a.timeout
    while True:
        statuses = Counter(http.get(f"/v1/documents/{i}").json()["status"] for i in ids)
        if not statuses["processing"] or time.monotonic() > deadline:
            break
        print(f"waiting: {statuses['processing']} of {len(ids)} still processing", flush=True)
        time.sleep(5)
    print("done: " + ", ".join(f"{k} {v}" for k, v in sorted(statuses.items())))
    if statuses["processing"]:
        sys.exit("timed out while documents were still processing; see the worker logs")


if __name__ == "__main__":
    main()
