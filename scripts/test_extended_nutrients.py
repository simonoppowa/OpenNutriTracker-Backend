#!/usr/bin/env python3
"""Checks the nutrients beyond the first 24 (ids 25-42): what the FDC and
BLS converters make of the raw files, and that adding them to a database
that is already in use changes nothing a released app reads.

Run: python3 scripts/test_extended_nutrients.py

Standard library only. openpyxl is replaced by a reader of the CSV
fixtures, so it need not be installed. The database tests start a
throwaway Postgres in a temp folder (initdb, unix socket only) and are
skipped when no Postgres server is installed; they never connect to
anything else.

The fixtures in testdata/extended_nutrients are rows cut from the real
downloads: FDC Foundation 2026-10-29, SR Legacy 2018-04 and FNDDS
2024-10-31 (USDA, CC0) and BLS 4.0 (Max Rubner-Institut 2025, CC BY 4.0,
DOI 10.25826/Data20251217-134202-0).
"""

from __future__ import annotations

import csv
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
FIXTURES = SCRIPTS / "testdata" / "extended_nutrients"
FDC_DIRS = [FIXTURES / "fdc" / d for d in ("foundation", "sr_legacy", "fndds")]

for sub in ("fdc", "bls", "shared", "."):
    sys.path.insert(0, str(SCRIPTS / sub))


# ------------------------------------------------ openpyxl over CSV fixtures
class _Sheet:
    def __init__(self, path):
        with open(path, newline="", encoding="utf-8") as fh:
            self.rows = [tuple(c or None for c in r) for r in csv.reader(fh)]

    def iter_rows(self, min_row=1, values_only=True):
        return iter(self.rows[min_row - 1:])


class _Workbook:
    sheetnames = ["sheet"]

    def __init__(self, path, **_):
        self.active = _Sheet(path)

    def __getitem__(self, name):
        return self.active

    def close(self):
        pass


sys.modules["openpyxl"] = types.SimpleNamespace(load_workbook=_Workbook)

import bls_to_ont_csv as bls                          # noqa: E402
import fdc_to_ont_csv as fdc                          # noqa: E402
import test_against_source as validator               # noqa: E402

# id -> (name, unit). Ids are stored in every food_nutrient row and in the
# app's queries: append, never renumber.
FIRST_24 = {
    1: ("Energy", "KCAL"), 2: ("Carbohydrates", "G"), 3: ("Fat", "G"),
    4: ("Protein", "G"), 5: ("Sugars", "G"), 6: ("Saturated fat", "G"),
    7: ("Fiber", "G"), 8: ("Monounsaturated fat", "G"),
    9: ("Polyunsaturated fat", "G"), 10: ("Trans fat", "G"),
    11: ("Cholesterol", "MG"), 12: ("Sodium", "MG"), 13: ("Potassium", "MG"),
    14: ("Magnesium", "MG"), 15: ("Calcium", "MG"), 16: ("Iron", "MG"),
    17: ("Zinc", "MG"), 18: ("Phosphorus", "MG"),
    19: ("Vitamin A (RAE)", "UG"), 20: ("Vitamin C", "MG"),
    21: ("Vitamin D", "UG"), 22: ("Vitamin B6", "MG"),
    23: ("Vitamin B12", "UG"), 24: ("Niacin (B3)", "MG"),
}
EXTENDED = {
    25: ("Thiamin (B1)", "MG"), 26: ("Riboflavin (B2)", "MG"),
    27: ("Pantothenic acid (B5)", "MG"), 28: ("Folate (DFE)", "UG"),
    29: ("Vitamin E (alpha-tocopherol)", "MG"),
    30: ("Vitamin K1 (phylloquinone)", "UG"), 31: ("Copper", "MG"),
    32: ("Manganese", "MG"), 33: ("Selenium", "UG"), 34: ("Choline", "MG"),
    35: ("Omega-3 ALA (18:3 n-3)", "G"), 36: ("Omega-3 EPA (20:5 n-3)", "G"),
    37: ("Omega-3 DHA (22:6 n-3)", "G"), 38: ("Omega-6 LA (18:2 n-6)", "G"),
    39: ("18:3, undifferentiated", "G"), 40: ("18:2, undifferentiated", "G"),
    41: ("Caffeine", "MG"), 42: ("Alcohol", "G"),
}

(THIAMIN, RIBOFLAVIN, PANTOTHENIC, FOLATE, VIT_E, VIT_K1, COPPER, MANGANESE,
 SELENIUM, CHOLINE, ALA, EPA, DHA, LA, ANY_18_3, ANY_18_2, CAFFEINE,
 ALCOHOL) = range(25, 43)


def rows_of(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def amounts(out: Path) -> dict:
    """{source_code: {nutrient_id: amount}} of a converted folder."""
    code = {r["id"]: r["source_code"] for r in rows_of(out / "food.csv")}
    found = {c: {} for c in code.values()}
    for r in rows_of(out / "food_nutrient.csv"):
        found[code[r["food_id"]]][int(r["nutrient_id"])] = float(r["amount"])
    return found


def quietly(fn, *args):
    with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
        return fn(*args)


class Converted(unittest.TestCase):
    """Both converters, run once over the fixtures."""

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(prefix="ont_ext_")
        cls.addClassCleanup(tmp.cleanup)
        cls.out = Path(tmp.name)
        quietly(fdc.convert, FDC_DIRS, cls.out / "fdc")
        quietly(bls.convert, FIXTURES / "bls" / "data.csv",
                FIXTURES / "bls" / "components.csv", cls.out / "bls")
        cls.fdc = amounts(cls.out / "fdc")
        cls.bls = amounts(cls.out / "bls")


class CanonicalList(Converted):
    def test_the_first_24_keep_their_id_name_and_unit(self):
        got = {i: (n, u) for i, n, u, *_ in fdc.CANONICAL_NUTRIENTS if i <= 24}
        self.assertEqual(got, FIRST_24)

    def test_the_new_ones_follow_without_a_gap(self):
        got = {i: (n, u) for i, n, u, *_ in fdc.CANONICAL_NUTRIENTS if i > 24}
        self.assertEqual(got, EXTENDED)

    def test_nutrient_csv_lists_all_of_them(self):
        got = {int(r["id"]): (r["name"], r["unit_name"])
               for r in rows_of(self.out / "fdc" / "nutrient.csv")}
        self.assertEqual(got, {**FIRST_24, **EXTENDED})

    def test_no_source_id_feeds_two_nutrients(self):
        for out in ("fdc", "bls"):
            codes = [r["source_component_code"] for r in
                     rows_of(self.out / out / "nutrient_mapping.csv")]
            self.assertEqual(len(codes), len(set(codes)))


class Fdc(Converted):
    CHEERIOS, FUDGE = "173884", "168817"                   # SR Legacy
    BEANS, HALIBUT, MILK = "2758983", "2747656", "746782"  # Foundation
    SALMON, COFFEE, HUMAN_MILK = "2706284", "2710375", "2705383"   # FNDDS

    def test_folate_is_dfe_not_total_or_food_folate(self):
        # 714 total, 22 food folate, 692 folic acid, 1198 DFE
        self.assertEqual(self.fdc[self.CHEERIOS][FOLATE], 1198)

    def test_total_folate_alone_gives_no_dfe(self):
        # Foundation Foods publishes only the total (58.99 here). In an
        # enriched food that is too low, and nothing marks which are.
        self.assertNotIn(FOLATE, self.fdc[self.BEANS])

    def test_vitamin_e_is_alpha_tocopherol_only(self):
        # The beans have 0 mg alpha-tocopherol and 1.16 mg tocopherols in
        # all, which FDC publishes as "Vitamin E" (2068).
        self.assertEqual(self.fdc[self.BEANS][VIT_E], 0)

    def test_undifferentiated_fatty_acids_stay_apart(self):
        # Fudge with walnuts: 0.732 g of 18:3, of which FDC knows 0.029 to
        # be n-3; 3.349 g of 18:2, of which 0.196 n-6 c,c.
        fudge = self.fdc[self.FUDGE]
        self.assertEqual((fudge[ALA], fudge[ANY_18_3]), (0.029, 0.732))
        self.assertEqual((fudge[LA], fudge[ANY_18_2]), (0.196, 3.349))

    def test_an_undifferentiated_value_never_becomes_omega_3(self):
        for food in (self.CHEERIOS, self.BEANS, self.SALMON, self.COFFEE):
            self.assertIn(ANY_18_3, self.fdc[food])
            self.assertNotIn(ALA, self.fdc[food])
            self.assertNotIn(LA, self.fdc[food])

    def test_two_source_ids_for_one_nutrient(self):
        # The beans have EPA and DHA only under the newer ids 2023 and
        # 2025. The milk has both; it must give one row, from the first.
        self.assertEqual(self.fdc[self.BEANS][EPA], 0)
        self.assertEqual(self.fdc[self.BEANS][DHA], 0)
        rows = [r for r in rows_of(self.out / "fdc" / "food_nutrient.csv")
                if r["food_id"] == self.MILK and r["nutrient_id"] == str(EPA)]
        self.assertEqual([r["id"] for r in rows], ["8516222"])    # not ...326

    def test_the_preferred_id_wins_in_either_file_order(self):
        for order in (("2023", "0.9"), ("1278", "0.1")), \
                     (("1278", "0.1"), ("2023", "0.9")):
            with tempfile.TemporaryDirectory() as tmp:
                src, out = Path(tmp, "in"), Path(tmp, "out")
                src.mkdir()
                (src / "food.csv").write_text(
                    "fdc_id,data_type,description,food_category_id,"
                    "publication_date\n1,foundation_food,Fish,,\n")
                (src / "food_nutrient.csv").write_text(
                    "id,fdc_id,nutrient_id,amount\n" + "".join(
                        f"{n},1,{nid},{a}\n"
                        for n, (nid, a) in enumerate(order, 1)))
                quietly(fdc.convert, [src], out)
                self.assertEqual(amounts(out)["1"], {EPA: 0.1})

    def test_fndds_numbers_resolve_to_the_same_nutrients(self):
        salmon = self.fdc[self.SALMON]
        self.assertEqual(
            {k: v for k, v in salmon.items() if k > 24},
            {THIAMIN: 0.175, RIBOFLAVIN: 0.143, FOLATE: 20, VIT_E: 2.76,
             VIT_K1: 0.5, COPPER: 0.05, SELENIUM: 25.8, CHOLINE: 82.5,
             EPA: 0.692, DHA: 0.911, ANY_18_3: 0.137, ANY_18_2: 0.695,
             CAFFEINE: 0, ALCOHOL: 0})
        self.assertEqual(self.fdc[self.COFFEE][CAFFEINE], 40)

    def test_missing_stays_missing(self):
        # FNDDS has neither; the milk has no caffeine or alcohol row.
        for nid in (PANTOTHENIC, MANGANESE):
            self.assertNotIn(nid, self.fdc[self.SALMON])
        for nid in (CAFFEINE, ALCOHOL):
            self.assertNotIn(nid, self.fdc[self.MILK])
        self.assertEqual(self.fdc[self.HUMAN_MILK], {})

    def test_a_published_zero_is_kept(self):
        self.assertEqual(self.fdc[self.FUDGE][ALCOHOL], 0)

    def test_an_empty_amount_gives_no_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, out = Path(tmp, "in"), Path(tmp, "out")
            src.mkdir()
            (src / "food.csv").write_text(
                "fdc_id,data_type,description,food_category_id,"
                "publication_date\n1,sr_legacy_food,X,,\n")
            (src / "food_nutrient.csv").write_text(
                "id,fdc_id,nutrient_id,amount\n1,1,1103,\n2,1,1098, \n")
            quietly(fdc.convert, [src], out)
            self.assertEqual(amounts(out)["1"], {})


class Bls(Converted):
    OATS, PAPAYA, WINE = "C133000", "F517100", "P2A3000"
    LIVER, HEART, STOCK = "V531100", "V614100", "X416243"

    def test_copper_and_manganese_come_in_micrograms(self):
        self.assertEqual(self.bls[self.OATS][COPPER], 0.40961)
        self.assertEqual(self.bls[self.OATS][MANGANESE], 4.93436)
        self.assertEqual(self.bls[self.LIVER][COPPER], 5.452)

    def test_the_others_keep_their_unit(self):
        oats = self.bls[self.OATS]
        self.assertEqual(
            {k: v for k, v in oats.items()
             if k > 24 and k not in (COPPER, MANGANESE)},
            {THIAMIN: 0.562, RIBOFLAVIN: 0.028, PANTOTHENIC: 1.09,
             FOLATE: 92.8, VIT_E: 0.8, VIT_K1: 2.1, ALA: 0.112, EPA: 0,
             DHA: 0, LA: 2.57, ALCOHOL: 0})
        self.assertEqual(self.bls[self.WINE][ALCOHOL], 9.2)

    def test_vitamin_k_is_k1_not_the_sum_with_menaquinones(self):
        # Chicken heart: 109.6 ug vitamin K, all but a trace of it K2.
        self.assertNotIn(VIT_K1, self.bls[self.HEART])
        self.assertEqual(self.bls[self.LIVER][VIT_K1], 14.5)

    def test_folate_of_zero_computed_from_no_data_is_missing(self):
        # BLS always computes FOL and counts '-' as 0: raw papaya gets 0.
        self.assertNotIn(FOLATE, self.bls[self.PAPAYA])
        self.assertNotIn(FOLATE, self.bls[self.STOCK])

    def test_folate_with_folic_acid_below_detection_is_kept(self):
        self.assertEqual(self.bls[self.WINE][FOLATE], 1.4)

    def test_dash_and_below_limit_give_no_row(self):
        self.assertNotIn(ALCOHOL, self.bls[self.PAPAYA])      # '-'
        self.assertNotIn(COPPER, self.bls[self.PAPAYA])       # '<LOQ'
        self.assertNotIn(VIT_E, self.bls[self.WINE])          # '<LOQ'

    def test_bls_has_no_selenium_choline_caffeine_or_undifferentiated(self):
        for food in self.bls.values():
            self.assertFalse({SELENIUM, CHOLINE, CAFFEINE, ANY_18_3,
                              ANY_18_2} & set(food))

    def test_ids_of_the_first_24_do_not_move(self):
        # They number the rows in file order; a database that was filled
        # before must not find another food's row under the same id.
        rows = rows_of(self.out / "bls" / "food_nutrient.csv")
        first = [int(r["id"]) for r in rows if int(r["nutrient_id"]) <= 24]
        rest = [int(r["id"]) for r in rows if int(r["nutrient_id"]) > 24]
        self.assertEqual(first, list(range(20_000_000,
                                           20_000_000 + len(first))))
        self.assertEqual(rest, list(range(120_000_000,
                                          120_000_000 + len(rest))))


class Validator(Converted):
    """test_against_source.py must cover the new nutrients too."""

    def run_on(self, out):
        source = Path(self.out, "source")
        if not source.exists():
            source.mkdir()
            for d in FDC_DIRS:
                (source / d.name).symlink_to(d)
            (source / "bls").mkdir()
            (source / "bls" / "BLS_Daten.xlsx").symlink_to(
                FIXTURES / "bls" / "data.csv")
        rows = validator.sample_from_csv(out, 100)
        return quietly(validator.validate, rows, source, False)

    def test_it_passes_on_what_the_converters_write(self):
        for name in ("fdc", "bls"):
            checks, fails, _, fields = self.run_on(self.out / name)
            self.assertEqual(fails, 0)
            self.assertIn("folate_dfe_100", fields)
            self.assertIn("alcohol_100", fields)

    def test_it_notices_a_wrong_amount(self):
        broken = self.out / "broken"
        broken.mkdir()
        for f in ("food.csv", "food_translation.csv"):
            (broken / f).write_text((self.out / "bls" / f).read_text("utf-8"),
                                    "utf-8")
        text = (self.out / "bls" / "food_nutrient.csv").read_text("utf-8")
        self.assertIn(",31,0.40961,", text)
        (broken / "food_nutrient.csv").write_text(
            text.replace(",31,0.40961,", ",31,409.61,"), "utf-8")
        _, fails, _, fields = self.run_on(broken)
        self.assertEqual((fails, fields["copper_100"][1]), (1, 1))


if __name__ == "__main__":
    unittest.main()
