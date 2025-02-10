#!/usr/bin/env python3
"""Recover blog images from the Wayback Machine on a GitHub Actions runner."""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import socket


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
    rows = None
    for scheme in ("https", "http"):
        for attempt in range(4):
            try:
                req = urllib.request.Request(
                    url.replace("https://", f"{scheme}://", 1),
                    headers={"User-Agent": "Mozilla/5.0"},
                )
                with urllib.request.urlopen(req, timeout=90) as resp:
                    rows = json.loads(resp.read().decode())
                break
            except Exception as exc:  # noqa: BLE001
                print(f"  cdx attempt {scheme} {attempt + 1} failed: {str(exc)[:100]}", flush=True)
                time.sleep(10 * (attempt + 1))
        if rows is not None:
            break
    if rows is None:
        raise RuntimeError("CDX wildcard query failed on all attempts")
    records = {}
    for row in rows[1:]:  # first row is the column header
        original, timestamp = row[0], row[1]
        path = re.sub(r"^https?://" + re.escape(HOST) + r"/", "", original)
        records[path] = timestamp
    return records


def cdx_records_per_path(path):
    """Fallback: query CDX for a single path."""
    url = (
        "https://web.archive.org/cdx/search/cdx"
        f"?url={HOST}/{path}"
        "&output=json"
        "&filter=statuscode:200"
        "&filter=mimetype:image/.*"
        "&fl=original,timestamp,length,digest,statuscode,mimetype"
        "&collapse=digest"
    )
    for scheme in ("https", "http"):
        for attempt in range(3):
            try:
                req = urllib.request.Request(
                    url.replace("https://", f"{scheme}://", 1),
                    headers={"User-Agent": "Mozilla/5.0"},
                )
                with urllib.request.urlopen(req, timeout=60) as resp:
                    rows = json.loads(resp.read().decode())
                for row in rows[1:]:
                    return row[1]  # timestamp
                return None
            except Exception:  # noqa: BLE001
                time.sleep(5 * (attempt + 1))
    return None


def fetch_archive(path, timestamp):
    url = f"https://web.archive.org/web/{timestamp}id_/http://{HOST}/{path}"
    last = None
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=120) as resp:
                return resp.read()
        except Exception as exc:  # noqa: BLE001
            last = exc
            print(f"    fetch attempt {attempt + 1} failed for {path}: {str(exc)[:100]}", flush=True)
            time.sleep(8 * (attempt + 1))
    raise last


def main():
    with open(os.path.join(HERE, "missing_images.json"), encoding="utf-8") as fp:
        wanted = set(json.load(fp))
    print(f"checking {len(wanted)} images against Wayback CDX ...", flush=True)

    try:
        records = cdx_records()
        print(f"total archived URLs under {HOST}: {len(records)}", flush=True)
        found = sorted(p for p in wanted if p in records)
    except Exception as exc:  # noqa: BLE001
        print(f"wildcard CDX failed ({exc}); falling back to known paths", flush=True)
        records = {}
        found = []
        # known captures from the earlier successful CDX query (run 2)
        for p in ["dedecms/dede-file-upload-bypass-3.png", "dedecms/dede-file-upload-bypass-9.png"]:
            ts = cdx_records_per_path(p)
            if ts:
                records[p] = ts
                found.append(p)
            else:
                print(f"  no capture for {p}", flush=True)
        print(f"known-path query complete: {len(found)} found", flush=True)
    print(f"of the {len(wanted)} wanted images, {len(found)} have Wayback captures", flush=True)

    summary_path = os.path.join(OUT, "wayback_cdx_summary.txt")
    os.makedirs(os.path.dirname(summary_path), exist_ok=True)
    with open(summary_path, "w", encoding="utf-8") as fp:
        fp.write(f"archived URLs under {HOST}: {len(records)}\n")
        for p in sorted(records):
            wanted_mark = "  <-- WANTED" if p in wanted else ""
            fp.write(f"{p}{wanted_mark}\n")
    print(f"summary written: {summary_path}", flush=True)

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
        time.sleep(0.8)

    print(f"done: {ok} recovered, {skip} skipped, {fail} failed", flush=True)
    return 0  # always succeed so the commit step runs; failures are reported above


if __name__ == "__main__":
    sys.exit(main())
