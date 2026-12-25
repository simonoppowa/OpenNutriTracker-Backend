#!/usr/bin/env python3
"""Convert Taiwan's official food composition dataset (食品營養成分資料集,
Taiwan Food and Drug Administration, TFDA) into CSV files matching the
multi-source Supabase schema (multisource_food_schema.mermaid) - the same
tables bls_to_ont_csv.py fills for BLS.

Emitted CSVs:

    food_source.csv       (1 row: tfda, with the licence's attribution)
    nutrient_mapping.csv  (source='tfda'; codes are the published names)
    food_category.csv     (published food groups, in Chinese, ids 90001+)
    food.csv              (ids 1_000_000_000 + the code, see food_id)
    food_translation.csv  (native Traditional Chinese names, 'zh-Hant')
    food_alias.csv        (the other published English and Chinese names)
    food_nutrient.csv     (canonical nutrients, ids from 100_000_000)

NOT emitted: nutrient.csv (shared list, ships with the FDC conversion) and
food_portion.csv: the file has a "weight per unit" (每單位重) but does not
say what the unit is or whether the weight includes inedible parts.

Usage:
    # with the csv auto-found under ./source/tfda (download_tfda.py):
    python tfda_to_ont_csv.py --output <out_dir>

    # or point at it explicitly:
    python tfda_to_ont_csv.py --data 20_2.csv --release 2026-10-05 \
        --output <out_dir>

Import after the FDC CSVs (FDC ships the shared `nutrient` table); append:
    python ../shared/import_fdc.py --csv-dir <out_dir> --append

Input
-----
Long format, one row per food x component, 17 columns, all values quoted
and numbers padded with spaces. The rows of one food are not always
together. An empty amount means "not measured" and gives no row here, so
it stays NULL; a published 0 stays 0. Amounts are per 100 g (每100克含量).

The file is refused, and nothing is written, when its columns, a component
or a unit differ from what is listed below: a unit that changed silently
would be wrong by a factor of 1000. Damaged rows (wrong number of fields,
no code or name, text instead of a number, two different values for the same
thing) are listed and refused too.

Mapping notes
-------------
Facts marked (checked, n) hold for the n foods with a value above 0 among
the 123 that are complete in the first 256 KiB of the October 2026 file. The
dataset page has no description of the components.

* Energy = 修正熱量 ("corrected energy"), then 熱量. The publisher does not
  explain the difference. (checked, 8) The two are equal without fibre, and
  with fibre the corrected value is lower by 2 kcal per gram, which is how
  Taiwan's labelling rules and BLS count fibre.
* Carbohydrates = 總碳水化合物, TOTAL carbohydrate including fibre, as FDC;
  BLS and TBCA give available carbohydrate. (checked, 123) It is 100 minus
  water, protein, fat and ash.
* Sugars = 糖質總量. (checked, 12) It is the sum of the six sugars measured:
  glucose, fructose, galactose, maltose, sucrose, lactose.
* Saturated fat = 脂肪酸S總量 (mg), then 飽和脂肪, the same value in g rounded
  to one decimal (checked). MUFA (脂肪酸M總量), PUFA (脂肪酸P總量) and trans
  fat (反式脂肪) are published in mg only -> x 0.001.
* Vitamin A: published as RE (視網醇當量), canonical is RAE. RE =
  retinol + beta-carotene/6 (checked, 3) + alpha-carotene/12 (checked, 1); RAE counts the carotenes
  half as much. So RAE = RE - beta-carotene/12 - alpha-carotene/24, or
  (RE + retinol)/2 where carotene was not measured. A food with RE alone,
  or with values that contradict each other, gets no vitamin A: RE can be
  twice the RAE of a plant food.
* Vitamin D = 維生素D總量(ug). (checked, 1) The I.U. row is 40 x that value.
* Niacin = 菸鹼素, vitamin B6 = 維生素B6, both mg; B12 in ug.
* origin stays empty, as the file does not say how a value was obtained;
  only vitamin A is 'calculated', here.
  data_points = 樣本數 where it is above 0.

Names
-----
* description = the first published English name. Several foods share one
  ("Tilapia" raw, boiled, fried), so those get the Chinese name after a
  comma: "Tilapia, 台灣鯛魚片(油煎)". Foods without an English name keep the
  Chinese one, as BLS keeps the German one.
* Chinese names are stored as published, under 'zh-Hant' (Traditional).
  'zh' stays free for Simplified names, which the app reads. This script
  does not convert between the scripts.

License: Open Government Data License, version 1.0 (Taiwan),
https://data.gov.tw/license. The attribution statement of its exhibit is
written to food_source.license_note and must be shown with the data.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path

FOOD_ID_BASE = 1_000_000_000       # + the code, see food_id
NUTRIENT_ID_BASE = 100_000_000
CATEGORY_ID_BASE = 90_000
ZH_LOCALE = "zh-Hant"
DEFAULT_SOURCE_DIR = Path("source") / "tfda"    # what download_tfda.py fills

CATEGORY, KIND, CODE, NAME_ZH, COMMON_ZH, NAMES_EN, CONTENT = (
    "食品分類", "資料類別", "整合編號", "樣品名稱", "俗名", "樣品英文名稱",
    "內容物描述")
COMPONENT, UNIT, AMOUNT, SAMPLES = "分析項", "含量單位", "每100克含量", "樣本數"
COLUMNS = [CATEGORY, KIND, CODE, NAME_ZH, COMMON_ZH, NAMES_EN, CONTENT,
           "廢棄率", "分析項分類", COMPONENT, UNIT, AMOUNT, SAMPLES, "標準差",
           "每單位含量", "每單位重", "每單位重含量"]
KNOWN_KIND = "樣品基本資料"         # the only record type seen

# ---------------------------------------------------------------------------
# Canonical nutrient id (must match fdc_to_ont_csv.py) -> published
# components in priority order (first present per food wins):
# (component, published unit, unit_factor to the canonical unit)
# ---------------------------------------------------------------------------
TFDA_MAPPING = [
    (1,  [("修正熱量", "kcal", 1), ("熱量", "kcal", 1)]),
    (2,  [("總碳水化合物", "g", 1)]),        # total, includes fibre
    (3,  [("粗脂肪", "g", 1)]),
    (4,  [("粗蛋白", "g", 1)]),
    (5,  [("糖質總量", "g", 1)]),
    (6,  [("脂肪酸S總量", "mg", 0.001), ("飽和脂肪", "g", 1)]),
    (7,  [("膳食纖維", "g", 1)]),
    (8,  [("脂肪酸M總量", "mg", 0.001)]),
    (9,  [("脂肪酸P總量", "mg", 0.001)]),
    (10, [("反式脂肪", "mg", 0.001)]),
    (11, [("膽固醇", "mg", 1)]),
    (12, [("鈉", "mg", 1)]),
    (13, [("鉀", "mg", 1)]),
    (14, [("鎂", "mg", 1)]),
    (15, [("鈣", "mg", 1)]),
    (16, [("鐵", "mg", 1)]),
    (17, [("鋅", "mg", 1)]),
    (18, [("磷", "mg", 1)]),
    # 19 vitamin A: derived from RE, see vitamin_a_rae
    (20, [("維生素C", "mg", 1)]),
    (21, [("維生素D總量(ug)", "ug", 1)]),
    (22, [("維生素B6", "mg", 1)]),
    (23, [("維生素B12", "ug", 1)]),
    (24, [("菸鹼素", "mg", 1)]),
]
VITA_ID = 19
RE, RETINOL, BETA, ALPHA = ("視網醇當量(RE)", "視網醇", "β-胡蘿蔔素",
                            "α-胡蘿蔔素")
# documented formulas -> nutrient_mapping rows (unit_factor 1, ug RAE)
VITA_RULES = [f"{RE}-{BETA}/12-{ALPHA}/24", f"({RE}+{RETINOL})/2"]

MAPPED_UNITS = {c: u for _, opts in TFDA_MAPPING for c, u, _ in opts}
MAPPED_UNITS.update({c: "ug" for c in (RE, RETINOL, BETA, ALPHA)})
# Known, deliberately not imported. Listed so that a new or renamed
# component stops the conversion instead of disappearing.
IGNORED_UNITS = {c: unit for unit, names in {
    "g": "水分 灰分 酒精含量 葡萄糖 果糖 半乳糖 麥芽糖 蔗糖 乳糖",
    "mg": "維生素B1 維生素B2 維生素E總量 α-維生素E當量(α-TE) α-生育酚 β-生育酚 "
          "γ-生育酚 δ-生育酚 錳 銅 水解胺基酸總量 天門冬胺酸(Asp) 酥胺酸(Thr) "
          "絲胺酸(Ser) 麩胺酸(Glu) 脯胺酸(Pro) 甘胺酸(Gly) 丙胺酸(Ala) "
          "胱胺酸(Cys) 纈胺酸(Val) 甲硫胺酸(Met) 異白胺酸(Ile) 白胺酸(Leu) "
          "酪胺酸(Tyr) 苯丙胺酸(Phe) 離胺酸(Lys) 組胺酸(His) 精胺酸(Arg) "
          "色胺酸(Trp) 酪酸(4:0) 己酸(6:0) 辛酸(8:0) 癸酸(10:0) 月桂酸(12:0) "
          "十三酸(13:0) 肉豆蔻酸(14:0) 十五酸(15:0) 棕櫚酸(16:0) 十七酸(17:0) "
          "硬脂酸(18:0) 十九酸(19:0) 花生酸(20:0) 山酸(22:0) 廿四酸(24:0) "
          "肉豆蔻烯酸(14:1) 棕櫚烯酸(16:1) 油酸(18:1) 鱈烯酸(20:1) "
          "芥子酸(22:1) 亞麻油酸(18:2) 次亞麻油酸(18:3) 十八碳四烯酸(18:4) "
          "花生油酸(20:4) 廿碳五烯酸(20:5) 廿二碳五烯酸(22:5) "
          "廿二碳六烯酸(22:6) 其他脂肪酸",
    "ug": "維生素D2 維生素D3 維生素K1 維生素K2(MK-4) 維生素K2(MK-7) 葉酸",
    "I.U.": "維生素A總量(IU) 維生素D總量(IU)",
    "": "P/M/S",
}.items() for c in names.split()}
KNOWN_UNITS = {**IGNORED_UNITS, **MAPPED_UNITS}

NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")


class SourceError(Exception):
    """The input is not what this converter was written for."""


def food_id(code: str) -> int:
    """'B0400401' -> 1_020_400_401. From the code and not from the position
    in the file, so that a food keeps its id in the next release and names
    reviewed for this one still belong to it."""
    if not re.fullmatch(r"[A-Z][0-9]{7}", code):
        raise SourceError(f"food code {code!r} is not a letter and 7 digits")
    return FOOD_ID_BASE + (ord(code[0]) - 64) * 10_000_000 + int(code[1:])


def clean(value: str) -> str:
    """Collapse whitespace, including the ideographic space."""
    return " ".join(value.split())


def parse_amount(value: str) -> float | None:
    """'         0.6' -> 0.6, '' -> None; ValueError for anything else."""
    s = value.strip()
    if not s:
        return None
    if not NUMBER_RE.fullmatch(s):
        raise ValueError(f"not a number: {s!r}")
    return float(s)


def short_title(description: str) -> str:
    """Concise display name: text before the first comma, capped at 80."""
    head = description.split(",")[0].strip()
    return (head or description.strip())[:80]


def split_names(value: str, separators: str) -> list[str]:
    """Published name lists, without empty entries."""
    return [n for n in map(clean, re.split(f"[{separators}]", value)) if n]


def english_names(value: str) -> list[str]:
    # mostly '; ', but also 'A、B' and 'A或B' ("or")
    return split_names(value, ";；、或")


def vitamin_a_rae(values: dict[str, float]) -> float | None:
    """ug RAE from the published RE and its parts (see the module notes)."""
    re_ = values.get(RE)
    if not re_:
        return re_                               # None, or a published 0
    if BETA in values:
        rae = re_ - values[BETA] / 12 - values.get(ALPHA, 0) / 24
    elif RETINOL in values:
        rae = (re_ + values[RETINOL]) / 2
    else:
        return None
    # RAE lies between half the RE (all carotene) and the RE (all retinol);
    # 1 ug of room because RE is published as a whole number.
    return max(rae, 0.0) if re_ / 2 - 1 <= rae <= re_ + 1 else None


def make_distinct(names: list[str], *extras: list[str]) -> list[str]:
    """Append the first extra to every name that occurs more than once,
    then the next extra to those that still do."""
    for extra in extras:
        count = Counter(n.casefold() for n in names)
        names = [f"{n}, {x}" if x and count[n.casefold()] > 1 else n
                 for n, x in zip(names, extra)]
    return names


def read_foods(data_csv: Path) -> dict[str, dict]:
    """code -> {meta, values, samples}, the last two by component. Only
    mapped components are kept. Raises SourceError as described in the docstring."""
    foods: dict[str, dict] = {}
    raw_seen: dict[tuple[str, str], str] = {}
    unknown: Counter = Counter()
    damaged: list[str] = []
    found: set[str] = set()

    with open(data_csv, newline="", encoding="utf-8-sig") as fh:
        reader = csv.reader(fh)
        header = next(reader, [])
        if header != COLUMNS:
            raise SourceError(
                f"unexpected columns in {data_csv}\n"
                f"  missing: {[c for c in COLUMNS if c not in header]}\n"
                f"  new:     {[c for c in header if c not in COLUMNS]}\n"
                f"  expected this order: {COLUMNS}")
        for row in reader:
            if not row:                          # blank line
                continue
            where = f"line {reader.line_num}"
            if len(row) != len(COLUMNS):
                damaged.append(f"{where}: {len(row)} fields instead of "
                               f"{len(COLUMNS)}")
                continue
            r = dict(zip(COLUMNS, row))
            component, unit = r[COMPONENT].strip(), r[UNIT].strip()
            code = r[CODE].strip()
            where += f" ({code or 'no code'}, {component or 'no component'})"
            if not code or not clean(r[NAME_ZH]) or not component:
                damaged.append(f"{where}: code, name or component is empty")
                continue
            if r[KIND].strip() != KNOWN_KIND:
                unknown[f"record type {r[KIND].strip()!r}"] += 1
                continue
            if KNOWN_UNITS.get(component) != unit:
                known = KNOWN_UNITS.get(component)
                unknown[f"component {component!r} in {unit!r}" + (
                    f", expected {known!r}" if known is not None else "")] += 1
                continue

            meta = {k: clean(r[k]) for k in
                    (CATEGORY, NAME_ZH, COMMON_ZH, NAMES_EN, CONTENT)}
            food = foods.setdefault(
                code, {"meta": meta, "values": {}, "samples": {}})
            if food["meta"] != meta:
                damaged.append(f"{where}: names or group differ from the "
                               "food's earlier rows")
                continue
            if component not in MAPPED_UNITS:
                continue
            try:
                amount = parse_amount(r[AMOUNT])
            except ValueError as e:
                damaged.append(f"{where}: {e}")
                continue
            raw = r[AMOUNT].strip()
            if raw_seen.setdefault((code, component), raw) != raw:
                damaged.append(f"{where}: second value {raw!r}, first was "
                               f"{raw_seen[code, component]!r}")
                continue
            found.add(component)
            if amount is not None:
                food["values"][component] = amount
                samples = r[SAMPLES].strip()
                if samples.isdigit() and int(samples) > 0:
                    food["samples"][component] = int(samples)

    if unknown:
        raise SourceError(
            "the file has content this converter does not know:\n"
            + "\n".join(f"  {what} ({n:,} rows)" for what, n in unknown.items())
            + "\nCheck what it means, then add it to TFDA_MAPPING or "
              "IGNORED_UNITS in tfda_to_ont_csv.py.")
    if damaged:
        text = "\n".join(f"  {d}" for d in damaged[:20])
        if len(damaged) > 20:
            text += f"\n  ... and {len(damaged) - 20:,} more"
        raise SourceError(f"{len(damaged):,} damaged rows:\n{text}\n"
                          "Download the file again. If they are still there, "
                          "decide what they mean and handle them in "
                          "read_foods.")
    if missing := sorted(set(MAPPED_UNITS) - found):
        raise SourceError(f"the file has no rows for {missing}")
    return foods


def name_foods(metas: list[dict], codes: list[str]) -> tuple[list, list]:
    """(English descriptions, Chinese names), each without duplicates."""
    zh = make_distinct([m[NAME_ZH] for m in metas],
                       [m[CONTENT] for m in metas], codes)
    en = [(english_names(m[NAMES_EN]) or [z])[0] for m, z in zip(metas, zh)]
    # a Chinese fallback is already unique; do not append it to itself
    en = make_distinct(en, [z if z != e else "" for e, z in zip(en, zh)], codes)
    for names in (zh, en):
        if len({n.casefold() for n in names}) != len(names):
            raise SourceError("two foods would still have the same name")
    return en, zh


def license_note(release: date) -> str:
    """The licence's 'Exhibit - Attribution', filled in. The dataset has no
    version number, so its number on the portal and its date stand in."""
    return (
        "Taiwan Food and Drug Administration, Ministry of Health and Welfare "
        f"(衛生福利部食品藥物管理署) {release.year} 食品營養成分資料集 "
        f"(food nutrient composition dataset), data.gov.tw no. 8543, "
        f"version of {release.isoformat()}. The Open Data is made available to the "
        "public under the Open Government Data License, User can make use of "
        "it when complying to the condition and obligation of its terms. "
        "Open Government Data License: https://data.gov.tw/license")


def convert(data_csv: Path, release: date, out_dir: Path) -> None:
    source = read_foods(data_csv)
    codes = sorted(source)
    metas = [source[c]["meta"] for c in codes]
    names_en, names_zh = name_foods(metas, codes)
    groups = sorted({m[CATEGORY] for m in metas if m[CATEGORY]})
    category_id = {g: CATEGORY_ID_BASE + i for i, g in enumerate(groups, 1)}

    foods, translations, aliases, food_nutrients = [], [], [], []
    no_rae = 0
    for i, (code, meta) in enumerate(zip(codes, metas)):
        fid = food_id(code)
        foods.append({
            "id": fid,
            "source": "tfda",
            "source_code": code,
            "description": names_en[i],
            "short_title": short_title(names_en[i]),
            "food_category_id": category_id.get(meta[CATEGORY], ""),
            "publication_date": "",
        })
        translations.append({"food_id": fid, "locale": ZH_LOCALE,
                             "description": names_zh[i], "source": "native"})
        for locale, names in (
                ("en", english_names(meta[NAMES_EN])),
                (ZH_LOCALE, [meta[NAME_ZH],
                             *split_names(meta[COMMON_ZH], ",，、;；")])):
            # the first one is the food's name already
            aliases += [{"food_id": fid, "locale": locale, "alias": n,
                         "source": "derived"}
                        for n in list(dict.fromkeys(names))[1:]]

        values, samples = source[code]["values"], source[code]["samples"]
        amounts = {}            # nutrient id -> (amount, samples, origin)
        for nid, options in TFDA_MAPPING:
            for component, _unit, factor in options:
                if component in values:
                    amounts[nid] = (values[component] * factor,
                                    samples.get(component, ""), "")
                    break                        # first available option wins
        rae = vitamin_a_rae(values)
        if rae is not None:
            amounts[VITA_ID] = (rae, "", "calculated")
        elif RE in values:
            no_rae += 1
        for nid in sorted(amounts):
            amount, n, origin = amounts[nid]
            food_nutrients.append({
                "id": NUTRIENT_ID_BASE + len(food_nutrients),
                "food_id": fid,
                "nutrient_id": nid,
                "amount": round(amount, 6),
                "origin": origin,
                "reference": "",
                "data_points": n,
                "min": "",
                "max": "",
            })
    if no_rae:
        print(f"  note: {no_rae} foods have RE but no usable retinol or "
              "carotene -> vitamin A stays NULL", file=sys.stderr)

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
          [{"code": "tfda",
            "name": "Taiwan Food Nutrient Composition Dataset "
                    "(食品營養成分資料集, TFDA)",
            "license_note": license_note(release)}],
          ["code", "name", "license_note"])
    write("nutrient_mapping",
          [{"source": "tfda", "source_component_code": c, "nutrient_id": nid,
            "unit_factor": f} for nid, opts in TFDA_MAPPING for c, _, f in opts]
          + [{"source": "tfda", "source_component_code": rule,
              "nutrient_id": VITA_ID, "unit_factor": 1} for rule in VITA_RULES],
          ["source", "source_component_code", "nutrient_id", "unit_factor"])
    write("food_category",
          [{"id": cid, "source": "tfda", "description": g}
           for g, cid in category_id.items()],
          ["id", "source", "description"])
    write("food", foods,
          ["id", "source", "source_code", "description", "short_title",
           "food_category_id", "publication_date"])
    write("food_translation", translations,
          ["food_id", "locale", "description", "source"])
    write("food_alias", aliases, ["food_id", "locale", "alias", "source"])
    write("food_nutrient", food_nutrients,
          ["id", "food_id", "nutrient_id", "amount", "origin",
           "reference", "data_points", "min", "max"])

    n_energy = sum(1 for r in food_nutrients if r["nutrient_id"] == 1)
    n_no_en = sum(1 for m in metas if not english_names(m[NAMES_EN]))
    print(f"\nDone. {len(foods):,} TFDA foods ({n_energy:,} with energy, "
          f"{n_no_en:,} without an English name) -> {out_dir}")


def discover(source_dir: Path) -> Path:
    """Newest tfda_<date>.csv under source_dir."""
    hits = sorted(source_dir.glob("tfda_*.csv"))
    if not hits:
        sys.exit(f"error: no tfda_*.csv under {source_dir} - run "
                 "download_tfda.py first, or pass --data")
    return hits[-1]


def release_date(value: str | None, data_csv: Path) -> date:
    text = value
    if text is None:
        m = re.fullmatch(r"tfda_(\d{4}-\d{2}-\d{2})", data_csv.stem)
        if not m:
            sys.exit(f"error: no release date in the name {data_csv.name} - "
                     "pass --release YYYY-MM-DD (the update date on "
                     "https://data.gov.tw/dataset/8543); the licence asks for "
                     "the year in the attribution")
        text = m.group(1)
    try:
        return date.fromisoformat(text)
    except ValueError:
        sys.exit(f"error: {text!r} is not a date like 2026-10-05")


def main() -> None:
    ap = argparse.ArgumentParser(
        description="Convert Taiwan's TFDA food composition CSV to "
                    "multi-source Supabase CSVs")
    ap.add_argument("--data", type=Path, default=None,
                    help="the unpacked csv (default: newest tfda_*.csv under "
                         "--source-dir)")
    ap.add_argument("--source-dir", type=Path, default=DEFAULT_SOURCE_DIR,
                    help="folder from download_tfda.py (default: ./source/tfda)")
    ap.add_argument("--release", default=None,
                    help="release date YYYY-MM-DD (default: from the file name)")
    ap.add_argument("--output", required=True, type=Path)
    args = ap.parse_args()

    data = args.data or discover(args.source_dir)
    if not data.is_file():
        sys.exit(f"error: {data} is not a file")
    release = release_date(args.release, data)
    print(f"data:    {data}\nrelease: {release}")
    try:
        convert(data, release, args.output)
    except (SourceError, UnicodeDecodeError, csv.Error) as e:
        sys.exit(f"error: {e}\nNothing was written.")


if __name__ == "__main__":
    main()
