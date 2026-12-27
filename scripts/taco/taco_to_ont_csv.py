#!/usr/bin/env python3
"""Convert the Brazilian food composition table TACO (4th edition,
NEPA/UNICAMP, 2011) into CSV files matching the multi-source Supabase schema
(multisource_food_schema.mermaid) - the same tables bls_to_ont_csv.py fills
for BLS. Not to be confused with TBCA (USP/FoRC), another Brazilian table.

Emitted CSVs:

    food_source.csv       (1 row: taco, with the citation)
    nutrient_mapping.csv  (source='taco'; codes are the column headings)
    food_category.csv     (the 15 published groups, in Portuguese, 100001+)
    food.csv              (ids 90_000_000 + the published food number)
    food_translation.csv  (native Portuguese names, 'pt-BR')
    food_nutrient.csv     (canonical nutrients, ids 110_000_000+)

NOT emitted: nutrient.csv (shared list, ships with the FDC conversion) and
food_portion.csv (TACO publishes no household measures).

Usage:
    # with the workbook auto-found under ./source/taco (download_taco.py):
    python taco_to_ont_csv.py --output <out_dir>

    # or point at it explicitly:
    python taco_to_ont_csv.py --data Taco-4a-Edicao.xlsx --output <out_dir>

Import after the FDC CSVs (FDC ships the shared `nutrient` table); append:
    python ../shared/import_fdc.py --csv-dir <out_dir> --append

Cells
-----
All values are per 100 g of edible part. The workbook holds unrounded means;
they are rounded here to the decimals of the printed table, so every amount
can be looked up in the publication. What is not a number is kept apart:

* 'Tr' (trace) was measured: the value rounds to 0 or lies below the limit
  of quantification. It becomes amount 0 with `max` = the largest value the
  table's legend allows for it, as FDC and CIQUAL record such results. A
  published 0 has no `max`.
* 'NA' (not applicable), '*' (being re-analysed) and an empty cell (not
  requested) say nothing about the amount: no row, so it stays NULL.

Anything else, an unexpected heading or a missing food stops the conversion
and nothing is written.

Mapping notes
-------------
* Energy = the kcal column. Carbohydrate is by difference and includes fibre,
  as FDC; BLS and TBCA give available carbohydrate. Both are 'calculated'.
* Vitamin A = the RAE column, already the canonical unit. Where RAE is empty
  but retinol is not (butter, cheese, eggs) it stays NULL: retinol alone
  leaves out the carotenes.
* Trans fat stays NULL: the table lists two trans fatty acids (18:1t, 18:2t)
  but no total, and their sum would understate it. Sugars, vitamin D and B12
  are not in the table.
* Foods whose energy is '*' have no macronutrients either (4 foods, among
  them whole milk). They are left out: the app would log them as 0 kcal.
* Fatty acids that add up to far more than the food's total fat are left out
  (2 foods, see FAT_LIMIT); the printed table has the same contradiction.

Names
-----
TACO has no English names. description is the published Portuguese name, as
BLS keeps the German one where it has no English. An unreviewed translation
there would look like a published name, because `food` has no column to mark
it. The same name goes into food_translation as native 'pt-BR'.

License: reproduction permitted provided the source is cited (pages ii and
iii of the printed table). The citation is in food_source.license_note.

Standard library only: the workbook is read as the zipped XML it is.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
import zipfile
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from xml.etree import ElementTree

FOOD_ID_BASE = 90_000_000          # + the food's number, 1-597
NUTRIENT_ID_BASE = 110_000_000     # + number * 100 + canonical nutrient id
CATEGORY_ID_BASE = 100_000
FOOD_COUNT = 597
LOCALE = "pt-BR"
DEFAULT_SOURCE_DIR = Path("source") / "taco"    # what download_taco.py fills

MAIN_SHEET, FAT_SHEET = "CMVCol taco3", "AGtaco3"
NUMBER, NAME = "A", "B"            # columns, in both sheets

# ---------------------------------------------------------------------------
# (canonical nutrient id (must match fdc_to_ont_csv.py), sheet, column,
#  heading with unit, printed decimals, upper limit of a trace, origin)
# Every published unit is the canonical one already, so all factors are 1.
# The limit is the larger of what rounds to 0 and the limit of quantification
# in the legend (page 65 for the main table, page 97 for the fatty acids).
# ---------------------------------------------------------------------------
TACO_MAPPING = [
    (1,  MAIN_SHEET, "D",  "Energia(kcal)",         0, None,   "calculated"),
    (2,  MAIN_SHEET, "I",  "Carbo-idrato(g)",       1, "0.1",  "calculated"),
    (3,  MAIN_SHEET, "G",  "Lipídeos(g)",           1, "0.1",  "analysis"),
    (4,  MAIN_SHEET, "F",  "Proteína(g)",           1, "0.1",  "analysis"),
    (6,  FAT_SHEET,  "C",  "Sa-turados(g)",         1, "0.05", "analysis"),
    (7,  MAIN_SHEET, "J",  "FibraAlimentar(g)",     1, "0.1",  "analysis"),
    (8,  FAT_SHEET,  "D",  "Mono-insaturados(g)",   1, "0.05", "analysis"),
    (9,  FAT_SHEET,  "E",  "Poli-insaturados(g)",   1, "0.05", "analysis"),
    (11, MAIN_SHEET, "H",  "Colesterol(mg)",        0, "1",    "analysis"),
    (12, MAIN_SHEET, "R",  "Sódio(mg)",             0, "0.5",  "analysis"),
    (13, MAIN_SHEET, "S",  "Potássio(mg)",          0, "0.5",  "analysis"),
    (14, MAIN_SHEET, "M",  "Magnésio(mg)",          0, "0.5",  "analysis"),
    (15, MAIN_SHEET, "L",  "Cálcio(mg)",            0, "0.5",  "analysis"),
    (16, MAIN_SHEET, "Q",  "Ferro(mg)",             1, "0.05", "analysis"),
    (17, MAIN_SHEET, "U",  "Zinco(mg)",             1, "0.05", "analysis"),
    (18, MAIN_SHEET, "P",  "Fósforo(mg)",           0, "0.5",  "analysis"),
    (19, MAIN_SHEET, "X",  "RAE(mcg)",              0, "3",    "calculated"),
    (20, MAIN_SHEET, "AC", "VitaminaC(mg)",         1, "1",    "analysis"),
    (22, MAIN_SHEET, "AA", "Piridoxina(mg)",        2, "0.03", "analysis"),
    (24, MAIN_SHEET, "AB", "Niacina(mg)",           2, "1",    "analysis"),
]
ENERGY, FAT, FATTY_ACIDS = 1, 3, (6, 8, 9)
NO_VALUE = {"", "NA", "*"}
TRACE = "Tr"
REANALYSED = "*"

# Fatty acids are dropped above 1.5 x total fat + 0.5 g. The two foods caught
# have 17.6 g in 2.4 g of fat (368, grilled beef) and 23.7 g in 12.7 g (485,
# quail egg). Smaller excesses come from separate analyses and rounding.
FAT_LIMIT = (Decimal("1.5"), Decimal("0.5"))

# Cells of the main sheet that differ from the printed table:
# (food number, column) -> (workbook, printed). The print wins. The workbook
# text is compared too, so a corrected workbook is noticed.
CORRECTIONS = {
    (17, "X"): ("Tr", ""),
    (58, "X"): ("", "18"),
    (145, "X"): ("43", "48"),
    (373, "AA"): (",0,02", "0.02"),
    (540, NAME): ("L", "Feijoada"),
}

SOURCE_NAME = "Tabela Brasileira de Composição de Alimentos (TACO)"
LICENSE_NOTE = (
    "Reproduction permitted provided the source is cited: Tabela Brasileira "
    "de Composição de Alimentos – TACO. 4ª edição revisada e ampliada. "
    "Campinas: NEPA/UNICAMP, 2011. https://www.nepa.unicamp.br")

XML = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


class SourceError(Exception):
    """The input is not what this converter was written for."""


def read_sheet(workbook: Path, name: str) -> list[dict[str, str]]:
    """The sheet's rows, each as column letter -> stripped cell text."""
    try:
        with zipfile.ZipFile(workbook) as zf:
            def xml(part):
                return ElementTree.fromstring(zf.read(part))

            shared = ["".join(t.text or "" for t in si.iter(f"{XML}t"))
                      for si in xml("xl/sharedStrings.xml").iter(f"{XML}si")]
            rel_id = {s.get("name"): s.get(f"{REL}id")
                      for s in xml("xl/workbook.xml").iter(f"{XML}sheet")}
            if name not in rel_id:
                raise SourceError(f"no sheet {name!r}, only {list(rel_id)}")
            target = {r.get("Id"): r.get("Target")
                      for r in xml("xl/_rels/workbook.xml.rels")}
            sheet = xml("xl/" + target[rel_id[name]])
    except (OSError, zipfile.BadZipFile, KeyError,
            ElementTree.ParseError) as e:
        raise SourceError(f"{workbook} is not a readable xlsx file ({e})")

    rows = []
    for row in sheet.iter(f"{XML}row"):
        cells = {}
        for c in row.iter(f"{XML}c"):
            v = c.find(f"{XML}v")
            text = "" if v is None else v.text or ""
            if text and c.get("t") == "s":
                text = shared[int(text)]
            cells[c.get("r").rstrip("0123456789")] = text.strip()
        rows.append(cells)
    return rows


def clean_name(name: str) -> str:
    """'Coco,  verde, cru' -> 'Coco, verde, cru'; 'Cerveja, pilsen 2' loses
    the number of its footnote."""
    name = re.sub(r",(?=\S)", ", ", " ".join(name.split()))
    return re.sub(r" \d$", "", name)


def short_title(description: str) -> str:
    """Concise display name: text before the first comma, capped at 80."""
    head = description.split(",")[0].strip()
    return (head or description.strip())[:80]


def parse_amount(text: str, decimals: int, trace_max: str | None
                 ) -> tuple[Decimal, str] | None:
    """(amount, max) as printed, None without a value; ValueError for text
    that is neither. max is empty unless the amount is a trace."""
    if text in NO_VALUE:
        return None
    if text == TRACE and trace_max is not None:
        return Decimal(0), trace_max
    # 15 digits, as Excel shows it: 4.4999999999999998E-2 is 0.045
    value = Decimal(f"{float(text):.15g}")
    value = value.quantize(Decimal(1).scaleb(-decimals), ROUND_HALF_UP)
    if not value.is_finite() or value < 0:
        raise ValueError(f"not an amount: {text!r}")
    return abs(value), ""               # abs: -0.03 g carbohydrate prints 0.0


def check_headings(rows: list[dict[str, str]], sheet: str) -> None:
    """The first three rows hold the headings, split over the rows."""
    for _, where, column, heading, *_ in TACO_MAPPING:
        if where == sheet:
            found = "".join(r.get(column, "") for r in rows[:3])
            if found != heading:
                raise SourceError(f"sheet {sheet!r}, column {column}: "
                                  f"expected {heading!r}, found {found!r}")


def read_foods(workbook: Path) -> list[dict]:
    """[{number, name, group, cells: {(sheet, column): text}}] in the table's
    order, corrected by CORRECTIONS."""
    main_rows = read_sheet(workbook, MAIN_SHEET)
    fat_rows = read_sheet(workbook, FAT_SHEET)
    check_headings(main_rows, MAIN_SHEET)
    check_headings(fat_rows, FAT_SHEET)

    fat_by_number = {int(r[NUMBER]): r for r in fat_rows
                     if r.get(NUMBER, "").isdecimal()}
    foods, group = [], ""
    for row in main_rows[3:]:
        first = row.get(NUMBER, "")
        if first == "Legenda":
            break
        if not first.isdecimal():
            # a group's title stands alone; page headings repeat in between
            if first and not any(v for c, v in row.items() if c != NUMBER):
                group = first
            continue
        number = int(first)
        for (n, column), (old, new) in CORRECTIONS.items():
            if n == number:
                if row.get(column, "") != old:
                    raise SourceError(
                        f"food {n}, column {column}: expected {old!r}, found "
                        f"{row.get(column, '')!r} - check CORRECTIONS against "
                        "the printed table")
                row = {**row, column: new}
        name = clean_name(row.get(NAME, ""))
        fat_row = fat_by_number.pop(number, {})
        fat_name = clean_name(fat_row.get(NAME, name))
        if not name or name.casefold() != fat_name.casefold():
            raise SourceError(f"food {number} is {name!r} in one sheet and "
                              f"{fat_name!r} in the other")
        foods.append({
            "number": number, "name": name, "group": group,
            "cells": {(sheet, column): (row if sheet == MAIN_SHEET
                                        else fat_row).get(column, "")
                      for _, sheet, column, *_ in TACO_MAPPING}})

    if [f["number"] for f in foods] != list(range(1, FOOD_COUNT + 1)):
        raise SourceError(f"expected the foods 1 to {FOOD_COUNT} in order, "
                          f"found {len(foods)}")
    if fat_by_number:
        raise SourceError(f"fatty acids of unknown foods {list(fat_by_number)}")
    return foods


def food_amounts(food: dict) -> dict[int, tuple[Decimal, str]]:
    """canonical nutrient id -> (amount, max) for what the food has."""
    amounts = {}
    for nid, sheet, column, heading, decimals, trace_max, _ in TACO_MAPPING:
        try:
            amount = parse_amount(food["cells"][sheet, column], decimals,
                                  trace_max)
        except (ValueError, ArithmeticError):
            raise SourceError(f"food {food['number']} ({food['name']}), "
                              f"{heading}: cannot read "
                              f"{food['cells'][sheet, column]!r}")
        if amount is not None:
            amounts[nid] = amount
    factor, room = FAT_LIMIT
    if FAT in amounts and sum(amounts[n][0] for n in FATTY_ACIDS
                              if n in amounts) > (
                                  factor * amounts[FAT][0] + room):
        for nid in FATTY_ACIDS:
            amounts.pop(nid, None)
        print(f"  note: {food['number']} {food['name']}: more fatty acids "
              "than fat -> they stay NULL", file=sys.stderr)
    return amounts


def convert(workbook: Path, out_dir: Path) -> None:
    source = read_foods(workbook)
    groups = list(dict.fromkeys(f["group"] for f in source))
    if "" in groups:
        raise SourceError("a food stands before the first group title")
    category_id = {g: CATEGORY_ID_BASE + i for i, g in enumerate(groups, 1)}

    foods, translations, food_nutrients = [], [], []
    for food in source:
        if food["cells"][MAIN_SHEET, "D"] == REANALYSED:
            print(f"  note: left out {food['number']} {food['name']}: energy "
                  "and macronutrients are being re-analysed", file=sys.stderr)
            continue
        fid = FOOD_ID_BASE + food["number"]
        foods.append({
            "id": fid,
            "source": "taco",
            "source_code": food["number"],
            "description": food["name"],
            "short_title": short_title(food["name"]),
            "food_category_id": category_id[food["group"]],
            "publication_date": "",
        })
        translations.append({"food_id": fid, "locale": LOCALE,
                             "description": food["name"], "source": "native"})
        amounts = food_amounts(food)
        for nid, *_, origin in TACO_MAPPING:
            if nid not in amounts:
                continue
            amount, trace_max = amounts[nid]
            food_nutrients.append({
                "id": NUTRIENT_ID_BASE + food["number"] * 100 + nid,
                "food_id": fid,
                "nutrient_id": nid,
                "amount": amount,
                "origin": origin,
                "reference": "",
                "data_points": "",
                "min": "",
                "max": trace_max,
            })

    # ------------------------------------------------------------------ write
    out_dir.mkdir(parents=True, exist_ok=True)

    def write(name: str, rows_, columns: list[str]) -> None:
        with open(out_dir / f"{name}.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=columns)
            w.writeheader()
            w.writerows(rows_)
        print(f"  {name:20s} {len(rows_):>7,} rows")

    print("Writing Supabase CSVs:")
    write("food_source",
          [{"code": "taco", "name": SOURCE_NAME, "license_note": LICENSE_NOTE}],
          ["code", "name", "license_note"])
    write("nutrient_mapping",
          [{"source": "taco", "source_component_code": heading,
            "nutrient_id": nid, "unit_factor": 1}
           for nid, _, _, heading, *_ in TACO_MAPPING],
          ["source", "source_component_code", "nutrient_id", "unit_factor"])
    write("food_category",
          [{"id": cid, "source": "taco", "description": g}
           for g, cid in category_id.items()],
          ["id", "source", "description"])
    write("food", foods,
          ["id", "source", "source_code", "description", "short_title",
           "food_category_id", "publication_date"])
    write("food_translation", translations,
          ["food_id", "locale", "description", "source"])
    write("food_nutrient", food_nutrients,
          ["id", "food_id", "nutrient_id", "amount", "origin",
           "reference", "data_points", "min", "max"])

    n_energy = sum(1 for r in food_nutrients if r["nutrient_id"] == ENERGY)
    n_trace = sum(1 for r in food_nutrients if r["max"])
    print(f"\nDone. {len(foods):,} TACO foods ({n_energy:,} with energy, "
          f"{n_trace:,} traces) -> {out_dir}")


def discover(source_dir: Path) -> Path:
    hits = sorted(source_dir.glob("*.xlsx"))
    if not hits:
        sys.exit(f"error: no xlsx under {source_dir} - run download_taco.py "
                 "first, or pass --data")
    return hits[0]


def main() -> None:
    ap = argparse.ArgumentParser(
        description="Convert the TACO workbook to multi-source Supabase CSVs")
    ap.add_argument("--data", type=Path, default=None,
                    help="Taco-4a-Edicao.xlsx (default: the xlsx under "
                         "--source-dir)")
    ap.add_argument("--source-dir", type=Path, default=DEFAULT_SOURCE_DIR,
                    help="folder from download_taco.py (default: ./source/taco)")
    ap.add_argument("--output", required=True, type=Path)
    args = ap.parse_args()

    data = args.data or discover(args.source_dir)
    print(f"data: {data}")
    try:
        convert(data, args.output)
    except SourceError as e:
        sys.exit(f"error: {e}\nNothing was written.")


if __name__ == "__main__":
    main()
