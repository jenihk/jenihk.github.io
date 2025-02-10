#!/usr/bin/env python3
"""Recover blog images from the Wayback Machine on a GitHub Actions runner."""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request


HOST = "jenisec.nos-eastchina1.126.net"
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))  # repo root (.github/recovery -> repo root)
OUT = os.path.join(ROOT, "recovered")


def cdx_records():
    url = (
        "https://web.archive.org/cdx/search/cdx"
        f"?url={HOST}/*"
        "&output=json"
        "&filter=statuscode:200"
        "&filter=mimetype:image/.*"
        "&fl=original,timestamp,length,digest,statuscode,mimetype"
        "&collapse=digest"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=180) as resp:
        rows = json.loads(resp.read().decode())
    records = {}
    for row in rows[1:]:  # first row is the column header
        original, timestamp = row[0], row[1]
        path = re.sub(r"^https?://" + re.escape(HOST) + r"/", "", original)
        records[path] = timestamp
    return records


def fetch_archive(path, timestamp):
    url = f"https://web.archive.org/web/{timestamp}id_/http://{HOST}/{path}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=180) as resp:
        return resp.read()


def main():
    with open(os.path.join(HERE, "missing_images.json"), encoding="utf-8") as fp:
        wanted = set(json.load(fp))
    print(f"checking {len(wanted)} images against Wayback CDX ...", flush=True)

    records = cdx_records()
    print(f"total archived URLs under {HOST}: {len(records)}", flush=True)
    found = sorted(p for p in wanted if p in records)
    print(f"of the {len(wanted)} wanted images, {len(found)} have Wayback captures", flush=True)

    ok = skip = fail = 0
    for path in found:
        try:
            data = fetch_archive(path, records[path])
            if not data or data[:2] == b"\x1f\x8b":
                print(f"  SKIP {path} ({len(data)} bytes)", flush=True)
                skip += 1
                continue
            out = os.path.join(OUT, *path.split("/"))
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with open(out, "wb") as fp:
                fp.write(data)
            ok += 1
            print(f"  OK {path} ({len(data)} bytes)", flush=True)
        except Exception as exc:  # noqa: BLE001
            fail += 1
            print(f"  FAIL {path}: {str(exc)[:120]}", flush=True)
        time.sleep(0.5)

    print(f"done: {ok} recovered, {skip} skipped, {fail} failed", flush=True)
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
