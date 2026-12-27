#!/usr/bin/env python3
"""Tests for the TACO downloader and converter on a small made-up workbook.
No network, no database, standard library only:

    python3 scripts/taco/test_taco.py
"""

import contextlib
import csv
import hashlib
import io
import re
import sys
import tempfile
import unittest
import zipfile
from decimal import Decimal
from pathlib import Path
from unittest import mock
from xml.sax.saxutils import escape

sys.path.insert(0, str(Path(__file__).resolve().parent))

import download_taco as dl       # noqa: E402
import taco_to_ont_csv as conv   # noqa: E402

MAIN, FAT = conv.MAIN_SHEET, conv.FAT_SHEET
COLUMN = {nid: (sheet, col) for nid, sheet, col, *_ in conv.TACO_MAPPING}
HEADINGS = {(sheet, col): text for _, sheet, col, text, *_ in conv.TACO_MAPPING}


def xlsx(path: Path, sheets: dict) -> None:
    """sheets: name -> rows, a row being column letter -> value. str goes in
    as a shared string, a number as a number, as in the real workbook."""
    main_ns = conv.XML.strip("{}")
    rel_ns = conv.REL.strip("{}")
    shared, parts = [], {}
    for i, rows in enumerate(sheets.values(), 1):
        body = ""
        for n, row in enumerate(rows, 1):
            body += f'<row r="{n}">'
            for col, value in row.items():
                if isinstance(value, str):
                    shared.append(value)
                    body += (f'<c r="{col}{n}" t="s"><v>{len(shared) - 1}</v></c>')
                elif value is None:
                    body += f'<c r="{col}{n}"/>'
                else:
                    body += f'<c r="{col}{n}"><v>{value!r}</v></c>'
            body += "</row>"
        parts[f"xl/worksheets/sheet{i}.xml"] = (
            f'<worksheet xmlns="{main_ns}"><sheetData>{body}</sheetData></worksheet>')
    parts["xl/sharedStrings.xml"] = (
        f'<sst xmlns="{main_ns}">'
        + "".join(f"<si><t>{escape(s)}</t></si>" for s in shared) + "</sst>")
    # listed in reverse: a sheet must be found by its name, not its position
    parts["xl/workbook.xml"] = (
        f'<workbook xmlns="{main_ns}" xmlns:r="{rel_ns}"><sheets>'
        + "".join(f'<sheet name="{escape(name)}" sheetId="{i}" r:id="rId{i}"/>'
                  for i, name in reversed(list(enumerate(sheets, 1))))
        + "</sheets></workbook>")
    parts["xl/_rels/workbook.xml.rels"] = (
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
        'relationships">'
        + "".join(f'<Relationship Id="rId{i}" Target="worksheets/sheet{i}.xml"/>'
                  for i in range(1, len(sheets) + 1)) + "</Relationships>")
    with zipfile.ZipFile(path, "w") as zf:
        for name, text in parts.items():
            zf.writestr(name, text)


def heading_rows(sheet: str) -> list:
    """The heading over three rows, split like 'Carbo-' / 'idrato' / '(g)'."""
    rows = [{}, {"A": "Número do"}, {"A": "Alimento"}]
    for (where, col), text in HEADINGS.items():
        if where == sheet:
            label, unit = re.fullmatch(r"(.*)(\(.*\))", text).groups()
            head, dash, tail = label.partition("-")
            if dash:
                rows[0][col] = head + dash
                label = tail
            rows[1][col], rows[2][col] = label + " ", unit
    return rows


class ConverterTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.foods = [
            {"A": "Cereais e derivados"},
            self.food(1, "Arroz, integral, cozido", {
                1: 123.53489250000001, 2: 25.809750000000001, 3: 1.0003,
                4: 2.58825, 6: 0.3, 8: 0.4, 9: 0.3, 11: "NA",
                12: 1.2446666666666666, 19: " ", 22: "Tr", 24: "Tr"}),
            {"A": "Número do", **{c: "x" for c in "CDEFG"}},   # page heading
            self.food(2, " Pão,de queijo ", {1: 363.1, 12: "Tr", 20: "*"}),
            {"A": "Bebidas (alcoólicas e não alcoólicas)"},
            self.food(3, "Cerveja, pilsen 2", {1: 40.7, 12: 0}),
            {"A": "Legenda"},
            {"A": "*", "B": "as análises estão sendo reavaliadas"},
        ]
        for name, value in (("FOOD_COUNT", 3), ("CORRECTIONS", {})):
            patch = mock.patch.object(conv, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    @staticmethod
    def food(number, name, amounts):
        """{sheet column: value}; fatty acids are marked for the other sheet."""
        row = {"A": number, "B": name}
        row.update({COLUMN[nid]: v for nid, v in amounts.items()})
        return row

    def workbook(self) -> Path:
        main, fat = heading_rows(MAIN), heading_rows(FAT)
        for row in self.foods:
            m = {k: v for k, v in row.items() if isinstance(k, str)}
            f = {k[1]: v for k, v in row.items() if k[0] == FAT}
            m.update({k[1]: v for k, v in row.items() if k[0] == MAIN})
            main.append(m)
            if f:
                fat.append({"A": row["A"], "B": row["B"], **f})
        path = self.dir / "taco.xlsx"
        xlsx(path, {MAIN: main, FAT: fat, "Aminoácidos TACO3": [{"A": "x"}]})
        return path

    def convert(self) -> dict:
        out = self.dir / "out"
        self.err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(self.err):
            conv.convert(self.workbook(), out)
        tables = {}
        for p in out.glob("*.csv"):
            with open(p, newline="", encoding="utf-8") as fh:
                tables[p.stem] = list(csv.DictReader(fh))
        return tables

    def amounts(self, number) -> dict:
        return {int(r["nutrient_id"]): (r["amount"], r["max"])
                for r in self.convert()["food_nutrient"]
                if int(r["food_id"]) == 90_000_000 + number}

    def assert_refused(self, message):
        with self.assertRaisesRegex(conv.SourceError, message):
            self.convert()
        self.assertFalse((self.dir / "out").exists(), "something was written")

    # ---- amounts
    def test_amounts_are_rounded_as_printed(self):
        a = self.amounts(1)
        self.assertEqual(a[1], ("124", ""))              # kcal, not kJ
        self.assertEqual(a[2], ("25.8", ""))
        self.assertEqual(a[4], ("2.6", ""))
        self.assertEqual(a[12], ("1", ""))               # sodium in mg
        self.assertEqual(a[6], ("0.3", ""))              # from the other sheet

    def test_trace_na_reanalysed_and_blank_are_not_a_published_zero(self):
        self.assertEqual(self.amounts(3)[12], ("0", ""))
        self.assertEqual(self.amounts(2)[12], ("0", "0.5"))
        self.assertEqual(self.amounts(1)[22], ("0", "0.03"))
        self.assertEqual(self.amounts(1)[24], ("0", "1"))
        self.assertNotIn(11, self.amounts(1))            # NA
        self.assertNotIn(19, self.amounts(1))            # a blank
        self.assertNotIn(13, self.amounts(1))            # no cell at all
        self.assertNotIn(20, self.amounts(2))            # *

    def test_ties_round_up_as_in_excel(self):
        for text, decimals, expected in (("4.4999999999999998E-2", 2, "0.05"),
                                         ("9.9499999999999993", 1, "10.0"),
                                         ("1.0549999999999997", 2, "1.06"),
                                         ("0.5", 0, "1")):
            self.assertEqual(conv.parse_amount(text, decimals, None),
                             (Decimal(expected), ""))

    def test_carbohydrate_just_below_zero_is_zero_without_a_sign(self):
        amount, _ = conv.parse_amount("-2.6666666666666172E-2", 1, "0.1")
        self.assertEqual(str(amount), "0.0")

    def test_anything_else_is_refused(self):
        for text in ("-0.2", "nan", "inf", "1,5", "tr", "?"):
            with self.assertRaises((ValueError, ArithmeticError), msg=text):
                conv.parse_amount(text, 1, "0.1")
        self.foods[1][COLUMN[12]] = "1,2"
        self.assert_refused(r"food 1 .*Sódio.*'1,2'")

    def test_a_trace_of_energy_is_refused(self):
        self.foods[1][COLUMN[1]] = "Tr"
        self.assert_refused("Energia")

    def test_fatty_acids_beyond_the_fat_are_dropped(self):
        self.foods[1].update({COLUMN[3]: 2.4, COLUMN[6]: 9.7, COLUMN[8]: 7.7})
        a = self.amounts(1)
        self.assertEqual(a[3], ("2.4", ""))
        self.assertFalse({6, 8, 9} & set(a))
        self.assertIn("1 Arroz", self.err.getvalue())

    def test_a_small_excess_of_fatty_acids_is_kept(self):
        self.foods[1].update({COLUMN[3]: 1.9, COLUMN[6]: 0.4, COLUMN[8]: 0.9,
                              COLUMN[9]: 1.3})
        self.assertTrue({6, 8, 9} <= set(self.amounts(1)))

    def test_nothing_is_said_about_what_taco_does_not_publish(self):
        mapped = {nid for nid, *_ in conv.TACO_MAPPING}
        self.assertEqual(set(range(1, 25)) - mapped, {5, 10, 21, 23})

    # ---- foods
    def test_a_food_under_reanalysis_is_left_out(self):
        self.foods[3][COLUMN[1]] = "*"
        t = self.convert()
        self.assertEqual([r["source_code"] for r in t["food"]], ["1", "3"])
        for table in ("food_nutrient", "food_translation"):
            self.assertNotIn("90000002", {r["food_id"] for r in t[table]})
        # the others keep their ids
        self.assertEqual([r["id"] for r in t["food"]], ["90000001", "90000003"])
        self.assertIn("left out 2", self.err.getvalue())

    def test_energy_not_applicable_keeps_the_food(self):
        self.foods[3][COLUMN[1]] = "NA"                  # salt
        self.assertEqual(len(self.convert()["food"]), 3)
        self.assertNotIn(1, self.amounts(2))

    def test_names_and_groups(self):
        t = self.convert()
        self.assertEqual([r["description"] for r in t["food"]],
                         ["Arroz, integral, cozido", "Pão, de queijo",
                          "Cerveja, pilsen"])
        self.assertEqual(t["food"][0]["short_title"], "Arroz")
        self.assertEqual({(r["locale"], r["source"])
                          for r in t["food_translation"]}, {("pt-BR", "native")})
        self.assertEqual([r["description"] for r in t["food_translation"]],
                         [r["description"] for r in t["food"]])
        self.assertEqual([r["description"] for r in t["food_category"]],
                         ["Cereais e derivados",
                          "Bebidas (alcoólicas e não alcoólicas)"])
        self.assertEqual([r["food_category_id"] for r in t["food"]],
                         ["100001", "100001", "100002"])

    def test_ids_are_unique_and_in_their_own_range(self):
        ids = [int(r["id"]) for r in self.convert()["food_nutrient"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(110_000_000 < i < 111_000_000 for i in ids))

    def test_the_source_row_cites_taco(self):
        row, = self.convert()["food_source"]
        self.assertEqual(row["code"], "taco")
        for part in ("TACO", "4ª edição", "NEPA/UNICAMP", "2011"):
            self.assertIn(part, row["license_note"])

    # ---- corrections
    def test_a_correction_replaces_the_cell(self):
        with mock.patch.object(conv, "CORRECTIONS",
                               {(3, COLUMN[12][1]): ("0", "7")}):
            self.assertEqual(self.amounts(3)[12], ("7", ""))

    def test_a_correction_that_no_longer_fits_is_reported(self):
        with mock.patch.object(conv, "CORRECTIONS",
                               {(3, COLUMN[12][1]): ("5", "7")}):
            self.assert_refused("expected '5', found '0'")

    # ---- a file that is not the expected one
    def test_a_changed_heading_is_refused(self):
        with mock.patch.dict(HEADINGS, {COLUMN[12]: "Sódio(g)"}):
            self.assert_refused(r"expected 'Sódio\(mg\)', found 'Sódio\(g\)'")

    def test_a_missing_food_is_refused(self):
        del self.foods[3]
        self.assert_refused("expected the foods 1 to 3 in order, found 2")

    def test_a_food_before_the_first_group_is_refused(self):
        del self.foods[0]
        self.assert_refused("before the first group")

    def test_different_names_in_the_two_sheets_are_refused(self):
        real = self.workbook

        def renamed():
            path = real()
            with zipfile.ZipFile(path) as zf:
                parts = {n: zf.read(n).decode() for n in zf.namelist()}
            texts = parts["xl/sharedStrings.xml"]
            i = texts.rindex("Arroz")
            parts["xl/sharedStrings.xml"] = texts[:i] + "Milho" + texts[i + 5:]
            with zipfile.ZipFile(path, "w") as zf:
                for n, text in parts.items():
                    zf.writestr(n, text)
            return path
        self.workbook = renamed
        self.assert_refused("food 1 is .* in one sheet")

    def test_unreadable_files_are_refused(self):
        for content in (b"", b"<html>not found</html>"):
            path = self.dir / "bad.xlsx"
            path.write_bytes(content)
            with self.assertRaisesRegex(conv.SourceError, "not a readable"):
                conv.convert(path, self.dir / "out")
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr("a.txt", "x")
        with self.assertRaisesRegex(conv.SourceError, "not a readable"):
            conv.convert(path, self.dir / "out")
        with self.assertRaisesRegex(conv.SourceError, "not a readable"):
            conv.convert(self.dir / "missing.xlsx", self.dir / "out")
        xlsx(path, {"Other": [{"A": "x"}]})
        with self.assertRaisesRegex(conv.SourceError, "no sheet"):
            conv.convert(path, self.dir / "out")


class DownloaderTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def run_main(self, *args):
        with mock.patch.object(sys, "argv", ["download_taco.py", *args]), \
                contextlib.redirect_stdout(io.StringIO()):
            dl.main()

    def test_only_the_checked_file_is_saved(self):
        good = b"the workbook"
        with mock.patch.object(dl, "SHA256", hashlib.sha256(good).hexdigest()):
            with mock.patch.object(dl, "download", return_value=good):
                self.run_main("--output", str(self.dir))
            target = self.dir / "taco" / dl.FILE_NAME
            self.assertEqual(target.read_bytes(), good)
            with mock.patch.object(dl, "download", return_value=b"<html>"), \
                    self.assertRaisesRegex(SystemExit, "not the workbook"):
                self.run_main("--output", str(self.dir))
            self.assertEqual(target.read_bytes(), good)  # not overwritten

    def test_a_saved_copy_is_checked_too(self):
        copy = self.dir / "copy.xlsx"
        copy.write_bytes(b"something else")
        with self.assertRaisesRegex(SystemExit, "not the workbook"):
            self.run_main("--output", str(self.dir), "--file", str(copy))
        with self.assertRaisesRegex(SystemExit, "--file"):
            self.run_main("--file", str(self.dir / "missing.xlsx"))
        self.assertFalse((self.dir / "taco").exists())

    def test_a_network_error_names_the_way_out(self):
        with mock.patch.object(dl, "download", side_effect=OSError("403")), \
                self.assertRaisesRegex(SystemExit, "403(.|\n)*--file"):
            self.run_main("--output", str(self.dir))


if __name__ == "__main__":
    unittest.main()
