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
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
SQL = SCRIPTS.parent / "sql"
MIGRATION = SQL / "migrations" / "2026-12-27_extended_nutrients.sql"
TOP_UP = SQL / "import_extended_nutrients.sql"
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


# What schema.sql expects of a Supabase project.
SUPABASE_STUB = """
create role anon; create role authenticated; 
create role service_role bypassrls;
grant usage on schema public to anon, authenticated, service_role;
alter default privileges in schema public
    grant select on tables to anon, authenticated, service_role;
create schema storage;
create table storage.buckets (id text primary key, name text, public boolean);
"""


@unittest.skipUnless(shutil.which("initdb") and shutil.which("pg_ctl")
                     and shutil.which("psql"), "no Postgres server installed")
class Database(Converted):
    """The steps a maintainer runs on the live database, on a throwaway one."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Short path: a unix socket path is limited to about 100 bytes.
        cls.pg = Path(tempfile.mkdtemp(prefix="ontpg"))
        cls.addClassCleanup(shutil.rmtree, cls.pg, ignore_errors=True)
        cls.env = {k: v for k, v in os.environ.items()
                   if not k.startswith("PG") and k != "SUPABASE_DB_URL"}
        cls.env.update(PGHOST=str(cls.pg), PGUSER="postgres", PGPORT="5432",
                       PGDATABASE="postgres", LC_ALL="C")
        cls.command("initdb", "-D", cls.pg / "data", "-U", "postgres",
                    "-A", "trust", "-E", "UTF8", "--locale=C", "--no-sync")
        cls.command("pg_ctl", "-D", cls.pg / "data", "-l", cls.pg / "log",
                    "-w", "-o", f"-k {cls.pg} -c listen_addresses=''",
                    "start")
        cls.addClassCleanup(cls.command, "pg_ctl", "-D", cls.pg / "data",
                            "-m", "immediate", "stop")
        cls.psql("postgres", SUPABASE_STUB)

        # The CSVs as the converters wrote them before the new nutrients.
        cls.old = cls.out / "old"
        for src in ("fdc", "bls"):
            shutil.copytree(cls.out / src, cls.old / src)
            for name, key in (("nutrient", "id"), ("food_nutrient", "nutrient_id"),
                              ("nutrient_mapping", "nutrient_id")):
                path = cls.old / src / f"{name}.csv"
                if path.exists():
                    rows = rows_of(path)
                    with open(path, "w", newline="", encoding="utf-8") as fh:
                        w = csv.DictWriter(fh, rows[0])
                        w.writeheader()
                        w.writerows(r for r in rows if int(r[key]) <= 24)

        # "live": the state of a database in use today. The BLS import file
        # now asks for the new nutrients first, so its check is taken out.
        cls.psql("postgres", "create database live")
        cls.psql("live", SUPABASE_STUB.split(";", 3)[3])
        cls.run_file("live", SQL / "schema.sql")
        cls.psql("live", "drop function extended_nutrients_by_food_ids(bigint[])")
        cls.run_file("live", SQL / "import_fdc.sql", cls.old / "fdc")
        text = (SQL / "import_bls.sql").read_text("utf-8")
        old_import = cls.out / "old_import_bls.sql"
        old_import.write_text(re.sub(r"do \$\$.*?end \$\$;", "", text, count=1,
                                     flags=re.S), "utf-8")
        cls.run_file("live", old_import, cls.old / "bls")
        cls.psql("live", """
            insert into food_translation (food_id, locale, description, source)
            values (2706284, 'fr', 'Saumon cru', 'verified');
            refresh materialized view food_summary""")

    @classmethod
    def command(cls, *cmd, cwd=None, stdin=None, ok=True):
        done = subprocess.run([str(c) for c in cmd], cwd=cwd, env=cls.env,
                              input=stdin, text=True, encoding="utf-8",
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if ok and done.returncode:
            raise AssertionError(f"{cmd[0]} failed:\n{done.stdout[-3000:]}")
        return done

    @classmethod
    def psql(cls, db, sql):
        return cls.command("psql", "-X", "-q", "-At", "-v", "ON_ERROR_STOP=1",
                           "-d", db, stdin=sql).stdout.strip()

    @classmethod
    def run_file(cls, db, path, cwd=None, ok=True):
        return cls.command("psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-d", db,
                           "-f", path, cwd=cwd, ok=ok)

    def setUp(self):
        self.psql("postgres", "drop database if exists t")
        self.psql("postgres", "create database t template live")

    def top_up(self, folder=None):
        for src in ("fdc", "bls"):
            self.run_file("t", TOP_UP, (folder or self.out) / src)

    def extended(self, db="t"):
        """{source_code: {nutrient id: amount or None}} from the function."""
        rows = self.psql(db, """
            select f.source_code, row_to_json(e)
            from extended_nutrients_by_food_ids(
                     (select array_agg(id) from food)) e
            join food f on f.id = e.food_id""")
        column = {c: i for i, c in validator.NUTRIENT_COLUMN.items()}
        found = {}
        for line in rows.splitlines():
            code, row = line.split("|", 1)
            row = json.loads(row)
            row.pop("food_id")
            found[code] = {column[c]: v for c, v in row.items()}
        return found

    def expected(self):
        found = {}
        for food in (self.fdc, self.bls):
            for code, vals in food.items():
                if any(n > 24 for n in vals):
                    found[code] = {n: vals.get(n) for n in EXTENDED}
        return found

    def what_the_app_reads(self):
        """Rows, columns, types, order, definitions and grants of everything
        a released app version calls."""
        return self.psql("t", """
            select row_to_json(s) from food_summary s order by food_id;
            select * from search_food_summary('salmon');
            select * from search_food_summary('milk', array['fdc_foundation']);
            select * from search_food_translation('Hafer', 'de');
            select * from food_summary_by_ids(array[2706284, 10000000]);
            select * from portions_by_food_ids(array[2706284], 'fr');
            select * from portion_labels_by_food_ids(array[2706284], 'fr');
            select * from food_translation order by food_id, locale;
            select attnum, attname, atttypid::regtype from pg_attribute
             where attrelid = 'food_summary'::regclass order by 1;
            select oid, relfilenode, relacl from pg_class
             where relname = 'food_summary';
            select oid, pg_get_functiondef(oid), proacl from pg_proc
             where pronamespace = 'public'::regnamespace and prolang =
                   (select oid from pg_language where lanname = 'sql')
               and proname <> 'extended_nutrients_by_food_ids' order by oid;
            select * from food_nutrient where nutrient_id <= 24 order by id;
            select * from food order by id""")

    def test_nothing_a_released_app_reads_changes(self):
        before = self.what_the_app_reads()
        self.assertIn("Saumon cru", before)
        self.assertIn("Fish, salmon, raw", before)
        self.run_file("t", MIGRATION)
        self.assertEqual(self.what_the_app_reads(), before)
        self.top_up()
        self.assertEqual(self.what_the_app_reads(), before)
        self.psql("t", "refresh materialized view food_summary")
        rows = "select row_to_json(s) from food_summary s order by food_id"
        self.assertEqual(self.psql("t", rows), self.psql("live", rows))

    def test_the_function_serves_what_was_converted(self):
        self.run_file("t", MIGRATION)
        self.assertEqual(self.extended(), {})           # before the import
        self.top_up()
        self.assertEqual(self.extended(), self.expected())
        self.assertIsNone(self.extended()["2706284"][ALA])

    def test_repeating_everything_changes_nothing(self):
        self.run_file("t", MIGRATION)
        self.top_up()
        rows = "select * from food_nutrient order by id"
        before = self.psql("t", rows)
        self.run_file("t", MIGRATION)
        self.top_up()
        self.assertEqual(self.psql("t", rows), before)

    def test_a_second_import_brings_changed_and_removed_values(self):
        self.run_file("t", MIGRATION)
        self.top_up()
        newer = self.out / "newer"
        shutil.copytree(self.out / "fdc", newer)
        self.addCleanup(shutil.rmtree, newer)
        path = newer / "food_nutrient.csv"
        lines = path.read_text("utf-8").splitlines(keepends=True)
        out = []
        for line in lines:
            _, food, nutrient, *_ = line.split(",")
            if (food, nutrient) == (Fdc.SALMON, str(SELENIUM)):
                line = line.replace(",25.8,", ",30.1,")
            if (food, nutrient) != (Fdc.SALMON, str(CHOLINE)):
                out.append(line)
        path.write_text("".join(out), "utf-8")
        self.run_file("t", TOP_UP, newer)
        want = self.expected()
        want[Fdc.SALMON].update({SELENIUM: 30.1, CHOLINE: None})
        self.assertEqual(self.extended(), want)

    def test_a_new_database_ends_up_with_the_same_values(self):
        self.psql("postgres", "drop database if exists fresh")
        self.psql("postgres", "create database fresh")
        self.psql("fresh", SUPABASE_STUB.split(";", 3)[3])
        self.run_file("fresh", SQL / "schema.sql")
        for _ in range(2):                  # the second replaces the first
            self.run_file("fresh", SQL / "import_fdc.sql", self.out / "fdc")
            self.run_file("fresh", SQL / "import_bls.sql", self.out / "bls")
        self.run_file("t", MIGRATION)
        self.top_up()
        self.assertEqual(self.extended("fresh"), self.expected())
        for rows in ("select * from food_nutrient order by id",
                     "select * from nutrient order by id",
                     "select * from nutrient_mapping order by 1, 2",
                     "select pg_get_functiondef("
                     "'extended_nutrients_by_food_ids'::regproc)"):
            self.assertEqual(self.psql("fresh", rows), self.psql("t", rows))

    def test_foods_are_matched_by_code_not_by_id(self):
        # BLS ids follow the file order, so they can differ between runs.
        self.psql("t", """
            alter table food_nutrient drop constraint food_nutrient_food_id_fkey;
            alter table food_translation drop constraint food_translation_food_id_fkey;
            update food_nutrient set food_id = food_id + 500 where food_id >= 10000000;
            update food_translation set food_id = food_id + 500 where food_id >= 10000000;
            update food set id = id + 500 where source = 'bls'""")
        self.run_file("t", MIGRATION)
        self.top_up()
        self.assertEqual(self.extended(), self.expected())

    def test_the_undo_in_the_header_restores_the_old_state(self):
        everything = ("select * from food_nutrient order by id;"
                      "select * from nutrient order by id;"
                      "select * from nutrient_mapping order by 1, 2;"
                      "select proname from pg_proc where pronamespace ="
                      " 'public'::regnamespace order by 1")
        before = self.psql("t", everything)
        self.run_file("t", MIGRATION)
        self.top_up()
        undo = re.search(r"-- To undo it.*?\n((?:--   [^\n]*\n)+)",
                         MIGRATION.read_text("utf-8"), re.S).group(1)
        self.psql("t", undo.replace("--   ", ""))
        self.assertEqual(self.psql("t", everything), before)

    def refused(self, path, folder, message):
        before = self.psql("t", "select * from food_nutrient order by id;"
                                "select * from food order by id")
        done = self.run_file("t", path, folder, ok=False)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn(message, done.stdout)
        self.assertEqual(self.psql("t", "select * from food_nutrient order by id;"
                                        "select * from food order by id"), before)

    def test_imports_refuse_to_run_before_the_migration(self):
        self.refused(TOP_UP, self.out / "fdc", "nutrients 25-42 missing")
        self.refused(SQL / "import_bls.sql", self.out / "bls",
                     "nutrients missing")

    def test_the_top_up_refuses_csvs_without_the_new_nutrients(self):
        self.run_file("t", MIGRATION)
        self.top_up()
        self.refused(TOP_UP, self.old / "fdc", "no nutrient above 24")

    def test_the_top_up_refuses_foods_that_are_not_there(self):
        self.run_file("t", MIGRATION)
        self.psql("t", "delete from food where source = 'bls'")
        self.refused(TOP_UP, self.out / "bls", "none of the foods")

    def test_the_migration_stops_when_an_id_is_taken(self):
        self.psql("t", "insert into nutrient values (30, 'Iodine', 'UG', 1)")
        self.refused(MIGRATION, None, 'nutrient 30 is "Iodine"')
        self.assertEqual(self.psql("t", "select count(*) from nutrient"), "25")

    def test_the_app_may_call_it_and_nobody_else(self):
        self.run_file("t", MIGRATION)
        self.top_up()
        call = "select count(*) from extended_nutrients_by_food_ids(array[2706284])"
        for role in ("anon", "authenticated", "service_role"):
            self.assertEqual(
                self.psql("t", f"set role {role}; {call}").splitlines()[-1], "1")
        acl = self.psql("t", "select proacl from pg_proc where proname ="
                             " 'extended_nutrients_by_food_ids'")
        self.assertNotRegex(acl, r"[{,]=X")                     # not PUBLIC

    def test_odd_id_lists(self):
        self.run_file("t", MIGRATION)
        self.top_up()
        for ids, n in (("array[2706284, 2706284]", "1"), ("array[1]", "0"),
                       ("'{}'", "0"), ("null", "0"),
                       ("array[2705383]", "0")):             # Milk, human
            self.assertEqual(self.psql(
                "t", f"select count(*) from extended_nutrients_by_food_ids({ids})"),
                n, ids)


if __name__ == "__main__":
    unittest.main()
