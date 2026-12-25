#!/usr/bin/env python3
"""Download Taiwan's official food composition dataset (食品營養成分資料集,
Taiwan Food and Drug Administration, TFDA) into a source folder.

Dataset page: https://data.gov.tw/dataset/8543 (updated every 3 months).
The CSV behind it is a zip with one member and needs no registration.
The zip carries no version number, only the date the file was written,
so the CSV is saved under that date:

    source/tfda/
      tfda_2026-10-05.csv        (one row per food x component, UTF-8)

The converter reads the release date from that name, because the licence
asks for the year in the attribution.

Then convert:
    python tfda_to_ont_csv.py --output ../../out/tfda   # reads source/tfda

Usage:
    python download_tfda.py                      # -> ./source/tfda
    python download_tfda.py --output source      # also -> ./source/tfda
    python download_tfda.py --zip ~/Downloads/20_2.csv.zip
        # a zip saved from the dataset page in a browser, if the site
        # refuses scripted requests

Guards: HTTPS on data.fda.gov.tw only (also after a redirect), a size
limit on the zip and on the unpacked CSV, and exactly one .csv member,
whose name is never used as a path.

License: Open Government Data License, version 1.0 (Taiwan),
https://data.gov.tw/license - reuse, changes and redistribution for any
purpose, with the attribution statement of its exhibit. Without the
statement the licence counts as never granted. The converter writes the
statement into food_source.license_note.

Standard library only (urllib, zipfile).
"""

from __future__ import annotations

import argparse
import datetime
import http.client
import sys
import tempfile
import urllib.request
import zipfile
import zlib
from pathlib import Path
from urllib.parse import urlsplit

URL = "https://data.fda.gov.tw/data/opendata/export/20/csv"
HOST = "data.fda.gov.tw"
UA = {"User-Agent": "Mozilla/5.0 (ont-tfda-downloader)"}
# The October 2026 release is a few MiB zipped and an estimated 80 MiB
# unpacked; the limits only have to stop a wrong or hostile file.
MAX_ZIP = 100 << 20
MAX_CSV = 500 << 20


def copy_limited(src, dest: Path, limit: int, what: str) -> None:
    done = 0
    with open(dest, "wb") as fh:
        while chunk := src.read(1 << 20):
            done += len(chunk)
            if done > limit:
                raise ValueError(f"{what} is larger than {limit >> 20} MiB")
            fh.write(chunk)
    print(f"  {what}: {done / (1 << 20):.1f} MiB")


def check_url(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname != HOST:
        raise ValueError(f"refusing {url} - expected https://{HOST}/...")


class SameHostRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)                        # before it is requested
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url: str, dest: Path) -> None:
    check_url(url)
    opener = urllib.request.build_opener(SameHostRedirect)
    with opener.open(urllib.request.Request(url, headers=UA),
                     timeout=180) as resp:
        copy_limited(resp, dest, MAX_ZIP, "zip")


def extract(zip_path: Path, dest_dir: Path) -> Path:
    """Unpack the one CSV as dest_dir/tfda_<release date>.csv."""
    with zipfile.ZipFile(zip_path) as zf:
        members = [i for i in zf.infolist() if not i.is_dir()]
        if len(members) != 1 or not members[0].filename.lower().endswith(".csv"):
            raise ValueError("expected exactly one .csv in the zip, found "
                             f"{[i.filename for i in members]}")
        info = members[0]
        try:
            released = datetime.date(*info.date_time[:3])
        except ValueError:                       # month or day 0
            released = datetime.date.min
        if released.year < 2016:                 # dataset published 2016
            raise ValueError("the zip has no usable release date "
                             f"{info.date_time[:3]} - unpack it by hand as "
                             "tfda_YYYY-MM-DD.csv with the update date shown "
                             "on https://data.gov.tw/dataset/8543")
        dest_dir.mkdir(parents=True, exist_ok=True)
        target = dest_dir / f"tfda_{released.isoformat()}.csv"
        part = target.with_suffix(".part")
        try:
            with zf.open(info) as src:           # reading to the end checks the CRC
                copy_limited(src, part, MAX_CSV, "csv")
            part.replace(target)
        finally:
            if part.exists():
                part.unlink()
    return target


def main() -> None:
    ap = argparse.ArgumentParser(
        description="Download + extract Taiwan's TFDA food composition CSV")
    ap.add_argument("--output", type=Path, default=Path("source"),
                    help="base source folder; the file goes to <output>/tfda "
                         "(default: ./source -> ./source/tfda)")
    ap.add_argument("--zip", type=Path, default=None,
                    help="use a zip saved in a browser from "
                         "https://data.gov.tw/dataset/8543 instead of "
                         "downloading")
    args = ap.parse_args()

    dest = args.output if args.output.name == "tfda" else args.output / "tfda"
    try:
        with tempfile.TemporaryDirectory(prefix="tfda_dl_") as tmp:
            zip_path = args.zip
            if zip_path is None:
                print(f"downloading {URL} ...")
                zip_path = Path(tmp) / "tfda.zip"
                download(URL, zip_path)
            target = extract(zip_path, dest)
    # RuntimeError: encrypted, or a compression zipfile does not know
    except (zipfile.BadZipFile, zlib.error, RuntimeError) as e:
        sys.exit(f"error: not a usable zip file ({e}) - run again, or save "
                 "the CSV zip from https://data.gov.tw/dataset/8543 in a "
                 "browser and pass it with --zip")
    except (OSError, ValueError, http.client.HTTPException) as e:
        sys.exit(f"error: {e}\nIf the site refuses the script, save the CSV "
                 "zip from https://data.gov.tw/dataset/8543 in a browser and "
                 "pass it with --zip")

    print(f"extracted -> {target}")
    print("\nThe data may only be shown with the attribution statement of the "
          "Open Government Data License (https://data.gov.tw/license).")


if __name__ == "__main__":
    main()
