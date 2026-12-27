#!/usr/bin/env python3
"""Download the Brazilian food composition table TACO (Tabela Brasileira de
Composicao de Alimentos, 4th edition, NEPA/UNICAMP, 2011) into a source
folder.

The workbook is the publisher's own, linked from
https://www.nepa.unicamp.br/publicacoes/tabela-taco-excel/ and needs no
registration:

    source/taco/
      Taco-4a-Edicao.xlsx

Then convert:
    python taco_to_ont_csv.py --output ../../out/taco   # reads source/taco

Usage:
    python download_taco.py                      # -> ./source/taco
    python download_taco.py --output source      # also -> ./source/taco
    python download_taco.py --file ~/Downloads/Taco-4a-Edicao.xlsx
        # a copy saved in a browser, if the site refuses scripted requests

Only the file with the SHA-256 below is accepted. The edition is final, and
the converter corrects five cells of exactly this file against the printed
table. If the publisher replaces it, those have to be looked at again.

License: reproduction in whole or in part is permitted provided the source
is cited ("E permitida a reproducao total ou parcial do material, desde que
seja citada a fonte", pages ii and iii of the printed table,
https://www.nepa.unicamp.br/publicacoes/tabela-taco-pdf/).

Standard library only.
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import sys
import urllib.request
from pathlib import Path

URL = ("https://nepa.unicamp.br/wp-content/uploads/sites/27/2023/10/"
       "Taco-4a-Edicao.xlsx")
PAGE = "https://www.nepa.unicamp.br/publicacoes/tabela-taco-excel/"
SHA256 = "a66b8ec528daeabc63bc2b015fc9bd8c6d76b941c2fc0ed93a4311d449302d14"
FILE_NAME = "Taco-4a-Edicao.xlsx"
MAX_BYTES = 10 << 20            # the file has 0.3 MiB
UA = {"User-Agent": "Mozilla/5.0 (ont-taco-downloader)"}


def download(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA),
                                timeout=60) as resp:
        return resp.read(MAX_BYTES + 1)


def save(data: bytes, dest_dir: Path) -> Path:
    """Write the workbook, if it is the one the converter was checked with."""
    digest = hashlib.sha256(data).hexdigest()
    if digest != SHA256:
        raise ValueError(
            f"this is not the workbook the converter was checked with\n"
            f"  expected SHA-256 {SHA256}\n  got              {digest}\n"
            "The site may have answered with a web page, or the publisher "
            "may have replaced the file. In the second case compare it with "
            "the printed table before changing SHA256 and CORRECTIONS.")
    dest_dir.mkdir(parents=True, exist_ok=True)
    target = dest_dir / FILE_NAME
    target.write_bytes(data)
    return target


def main() -> None:
    ap = argparse.ArgumentParser(description="Download the TACO workbook")
    ap.add_argument("--output", type=Path, default=Path("source"),
                    help="base source folder; the file goes to <output>/taco "
                         "(default: ./source -> ./source/taco)")
    ap.add_argument("--file", type=Path, default=None,
                    help=f"use a copy saved in a browser from {PAGE} instead "
                         "of downloading")
    args = ap.parse_args()

    dest = args.output if args.output.name == "taco" else args.output / "taco"
    try:
        if args.file is None:
            print(f"downloading {URL} ...")
            data = download(URL)
        else:
            data = args.file.read_bytes()
        target = save(data, dest)
    except (OSError, ValueError, http.client.HTTPException) as e:
        sys.exit(f"error: {e}\nIf the site refuses the script, save the "
                 f"workbook from {PAGE} in a browser and pass it with --file")
    print(f"saved -> {target}")
    print("\nThe data may only be shown with its source cited: TACO, "
          "4th edition, NEPA/UNICAMP, 2011.")


if __name__ == "__main__":
    main()
