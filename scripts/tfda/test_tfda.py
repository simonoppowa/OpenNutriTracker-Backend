#!/usr/bin/env python3
"""Tests for the TFDA downloader and converter, without network or database.

The sample is made up, in the published layout: 17 quoted columns, numbers
padded with spaces, rows of one food not together, empty amounts.

Run: python3 scripts/tfda/test_tfda.py
"""

from __future__ import annotations

import contextlib
import csv
import io
import sys
import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import download_tfda as dl                                        # noqa: E402
import tfda_to_ont_csv as conv                                    # noqa: E402

RELEASE = date(2026, 10, 5)

# code -> (group, Chinese name, common names, English names, content)
FOODS = {
    "X0000003": ("澱粉類", "紅地瓜", "番薯,地瓜", "Sweet potato; Red yam; Red yam",
                 "樣品狀態:生"),
    "X0000001": ("魚類", "測試魚(烤)", "", "Test fish; Trial fish ", "樣品狀態:熟"),
    "X0000002": ("魚類", "測試魚(生)", "", " test  fish　", "樣品狀態:生"),
    "X0000004": ("魚類", "無名魚", "", "", "樣品狀態:生"),
}
# amounts as published; a component that is not named here is left empty
VALUES = {
    "X0000003": {"熱量": "114", "修正熱量": "109", "總碳水化合物": "25.4",
                 "粗蛋白": "1.8", "粗脂肪": "0.0", "膳食纖維": "2.4",
                 "糖質總量": "5.1", "視網醇當量(RE)": "1049",
                 "β-胡蘿蔔素": "6285", "α-胡蘿蔔素": "20", "維生素B6": "0.27",
                 "葡萄糖": "1.5", "P/M/S": "1.00/1.69/3.20"},
    "X0000001": {"熱量": "472", "粗脂肪": "43.4", "飽和脂肪": "10.0",
                 "脂肪酸S總量": "10021", "脂肪酸M總量": "16000",
                 "脂肪酸P總量": "9000", "反式脂肪": "348.93", "膽固醇": "58",
                 "鈉": "59", "鉀": "371", "鎂": "32", "鈣": "6", "鐵": "0.8",
                 "鋅": "0.6", "磷": "259", "維生素C": "0.4", "菸鹼素": "1.21",
                 "維生素B12": "1.61", "維生素D總量(ug)": "114.50",
                 "視網醇當量(RE)": "82", "視網醇": "82"},
    "X0000002": {"飽和脂肪": "0.1", "視網醇當量(RE)": "7"},
    "X0000004": {},
}


def rows(components=None) -> list[dict]:
    """The sample, component by component, so foods are interleaved."""
    out = []
    for component in components or conv.KNOWN_UNITS:
        for code, (group, zh, common, en, content) in FOODS.items():
            amount = VALUES[code].get(component, "")
            r = dict.fromkeys(conv.COLUMNS, "")
            r.update({
                "食品分類": group, "資料類別": "樣品基本資料", "整合編號": code,
                "樣品名稱": zh, "俗名": common, "樣品英文名稱": en,
                "內容物描述": content, "分析項": component,
                "含量單位": conv.KNOWN_UNITS[component],
                "每100克含量": amount.rjust(18) if amount else "",
                "樣本數": "3" if amount else "0", "每單位重": "0.0克"})
            out.append(r)
    return out


class Converter(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.data = self.dir / "tfda_2026-10-05.csv"
        self.out = self.dir / "out"

    def write(self, sample, columns=conv.COLUMNS, tail=""):
        with open(self.data, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh, quoting=csv.QUOTE_ALL, lineterminator="\n")
            w.writerow(columns)
            w.writerows([r[c] for c in columns] for r in sample)
            fh.write(tail)

    def convert(self, sample, **kw):
        self.write(sample, **kw)
        self.log = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(self.log):
            conv.convert(self.data, RELEASE, self.out)

    def read(self, name):
        with open(self.out / f"{name}.csv", newline="", encoding="utf-8") as fh:
            return list(csv.DictReader(fh))

    def nutrients(self):
        code = {f["id"]: f["source_code"] for f in self.read("food")}
        out = {c: {} for c in FOODS}
        for r in self.read("food_nutrient"):
            out[code[r["food_id"]]][int(r["nutrient_id"])] = float(r["amount"])
        return out

    def refused(self, sample, *expected, **kw):
        with self.assertRaises(conv.SourceError) as ctx:
            self.convert(sample, **kw)
        for text in expected:
            self.assertIn(text, str(ctx.exception))
        self.assertFalse(self.out.exists(), "wrote output despite the error")

    # ------------------------------------------------------------- values
    def test_every_value_unit_and_gap(self):
        self.convert(rows())
        self.assertEqual(self.nutrients(), {
            "X0000003": {1: 109, 2: 25.4, 3: 0, 4: 1.8, 5: 5.1, 7: 2.4,
                         19: 524.416667, 22: 0.27},
            "X0000001": {1: 472, 3: 43.4, 6: 10.021, 8: 16, 9: 9, 10: 0.34893,
                         11: 58, 12: 59, 13: 371, 14: 32, 15: 6, 16: 0.8,
                         17: 0.6, 18: 259, 19: 82, 20: 0.4, 21: 114.5,
                         23: 1.61, 24: 1.21},
            "X0000002": {6: 0.1},                # RE alone is not RAE
            "X0000004": {},                      # empty is missing, never 0
        })
        self.assertIn("1 foods have RE", self.log.getvalue())

    def test_canonical_nutrients_are_all_mapped_once(self):
        self.assertEqual([nid for nid, _ in conv.TFDA_MAPPING]
                         + [conv.VITA_ID],
                         [n for n in range(1, 25) if n != 19] + [19])

    def test_vitamin_a(self):
        def rae(re_=None, ret=None, beta=None, alpha=None):
            given = {conv.RE: re_, conv.RETINOL: ret, conv.BETA: beta,
                     conv.ALPHA: alpha}
            return conv.vitamin_a_rae(
                {k: v for k, v in given.items() if v is not None})
        self.assertIsNone(rae())
        self.assertEqual(rae(0), 0)
        self.assertIsNone(rae(12))
        self.assertEqual(rae(100, 40), 70)
        self.assertAlmostEqual(rae(150, 50, 600), 100)
        self.assertAlmostEqual(rae(1, beta=3, alpha=0), 0.75)
        self.assertIsNone(rae(5, beta=600))      # contradicts itself
        self.assertIsNone(rae(5, ret=600))

    def test_samples_become_data_points(self):
        self.convert(rows())
        points = {r["nutrient_id"]: r["data_points"]
                  for r in self.read("food_nutrient")}
        self.assertEqual(points["12"], "3")
        self.assertEqual(points["19"], "")
        self.assertEqual({(r["origin"], r["nutrient_id"] == "19")
                          for r in self.read("food_nutrient")},
                         {("", False), ("calculated", True)})

    # -------------------------------------------------------------- names
    def test_names(self):
        self.convert(rows())
        self.assertEqual(
            [(f["id"], f["source_code"], f["description"], f["short_title"])
             for f in self.read("food")],
            [("1240000001", "X0000001", "Test fish, 測試魚(烤)", "Test fish"),
             ("1240000002", "X0000002", "test fish, 測試魚(生)", "test fish"),
             ("1240000003", "X0000003", "Sweet potato", "Sweet potato"),
             ("1240000004", "X0000004", "無名魚", "無名魚")])
        self.assertEqual(
            [(t["locale"], t["source"], t["description"])
             for t in self.read("food_translation")],
            [("zh-Hant", "native", FOODS[c][1]) for c in sorted(FOODS)])
        self.assertEqual(
            [(a["food_id"], a["locale"], a["alias"])
             for a in self.read("food_alias")],
            [("1240000001", "en", "Trial fish"),
             ("1240000003", "en", "Red yam"),
             ("1240000003", "zh-Hant", "番薯"),
             ("1240000003", "zh-Hant", "地瓜")])

    def test_ids_come_from_the_code(self):
        self.assertEqual(conv.food_id("B0400401"), 1_020_400_401)
        self.assertEqual(conv.food_id("A0000000"), 1_010_000_000)
        self.assertLess(conv.food_id("Z9999999"), 2**31)
        for code in ("0400401", "b0400401", "B040040", "B04004011", "B04004０1"):
            with self.assertRaisesRegex(conv.SourceError, "food code"):
                conv.food_id(code)

    def test_equal_chinese_names_get_the_content_then_the_code(self):
        def meta(content, en=""):
            return {conv.NAME_ZH: "魚", conv.NAMES_EN: en,
                    conv.CONTENT: content}
        en, zh = conv.name_foods(
            [meta("生"), meta("熟", "Fish"), meta("熟", "Fish"), meta("", "Fish")],
            ["A1", "A2", "A3", "A4"])
        self.assertEqual(zh, ["魚, 生", "魚, 熟, A2", "魚, 熟, A3", "魚"])
        self.assertEqual(en, ["魚, 生", "Fish, 魚, 熟, A2", "Fish, 魚, 熟, A3",
                              "Fish, 魚"])

    def test_english_separators(self):
        self.assertEqual(conv.english_names("A a、B或C ; ;D;"),
                         ["A a", "B", "C", "D"])

    # ------------------------------------------------- source and licence
    def test_attribution(self):
        self.convert(rows())
        note = self.read("food_source")[0]["license_note"]
        for part in ("衛生福利部食品藥物管理署", " 2026 食品營養成分資料集",
                     "version of 2026-10-05",
                     "The Open Data is made available to the public under the "
                     "Open Government Data License, User can make use of it "
                     "when complying to the condition and obligation of its "
                     "terms.",
                     "Open Government Data License: https://data.gov.tw/license"):
            self.assertIn(part, note)

    def test_mapping_rows_are_unique_and_categories_resolve(self):
        self.convert(rows())
        codes = [m["source_component_code"]
                 for m in self.read("nutrient_mapping")]
        self.assertEqual(len(codes), len(set(codes)))
        self.assertEqual({c["id"] for c in self.read("food_category")},
                         {f["food_category_id"] for f in self.read("food")})
        ids = [r["id"] for r in self.read("food_nutrient")]
        self.assertEqual(ids[0], "100000000")
        self.assertEqual(len(ids), len(set(ids)))

    def test_release_date(self):
        self.assertEqual(conv.release_date(None, self.data), RELEASE)
        self.assertEqual(conv.release_date("2025-01-31", Path("20_2.csv")),
                         date(2025, 1, 31))
        for value, name in ((None, "20_2.csv"), ("2026", "x.csv"),
                            (None, "tfda_2026-13-05.csv")):
            with self.assertRaises(SystemExit):
                conv.release_date(value, Path(name))

    # ------------------------------------------------------------ refusals
    def test_unknown_unit_component_or_record_type(self):
        for field, value, expected in (
                ("含量單位", "g", "component '鈉' in 'g', expected 'mg'"),
                ("分析項", "鈉離子", "component '鈉離子' in 'mg'"),
                ("資料類別", "其他", "record type '其他'")):
            with self.subTest(field):
                sample = rows()
                row = next(r for r in sample if r["分析項"] == "鈉")
                row[field] = value
                self.refused(sample, expected)

    def test_ignored_component_with_another_unit(self):
        sample = rows()
        next(r for r in sample if r["分析項"] == "葡萄糖")["含量單位"] = "mg"
        self.refused(sample, "'葡萄糖' in 'mg'")

    def test_columns_must_match(self):
        for columns in (conv.COLUMNS[:-1], conv.COLUMNS[::-1]):
            self.write(rows(), columns=columns)
            with self.assertRaisesRegex(conv.SourceError, "unexpected columns"):
                conv.read_foods(self.data)
        self.data.write_text("", encoding="utf-8")
        with self.assertRaisesRegex(conv.SourceError, "unexpected columns"):
            conv.read_foods(self.data)

    def test_missing_component(self):
        known = [c for c in conv.KNOWN_UNITS if c != "鈉"]
        self.refused(rows(known), "no rows for ['鈉']")

    def test_damaged_rows_are_refused(self):
        def second_value(sample, row):
            sample.append({**row, "每100克含量": "60"})
        damages = {
            "not a number: '<0.1'": lambda s, r: r.update(每100克含量="<0.1"),
            "not a number: '-59'": lambda s, r: r.update(每100克含量="-59"),
            "not a number: '1,059'": lambda s, r: r.update(每100克含量="1,059"),
            "code, name or component is empty": lambda s, r: r.update(整合編號=""),
            "names or group differ": lambda s, r: r.update(樣品名稱="別的魚"),
            "second value '60', first was '59'": second_value,
        }
        for expected, damage in damages.items():
            with self.subTest(expected):
                sample = rows()
                damage(sample, next(r for r in sample if r["分析項"] == "鈉"
                                    and r["整合編號"] == "X0000001"))
                self.refused(sample, "1 damaged rows", expected)

    def test_cut_off_last_row(self):
        self.refused(rows(), "3 fields instead of 17", tail='"魚類","樣","X1"\n')

    def test_repeated_row_and_blank_line_are_harmless(self):
        sample = rows()
        self.convert(sample + sample[:5], tail="\n")
        self.assertEqual(self.nutrients()["X0000001"][1], 472)


class Downloader(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        quiet = contextlib.redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)

    def zip(self, *members, when=(2026, 10, 5, 8, 0, 0)):
        path = self.dir / "in.zip"
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
            for name, data in members:
                zf.writestr(zipfile.ZipInfo(name, when), data)
        return path

    def test_extracts_under_the_release_date(self):
        target = dl.extract(self.zip(("20_2.csv", b"abc")), self.dir / "tfda")
        self.assertEqual(target, self.dir / "tfda" / "tfda_2026-10-05.csv")
        self.assertEqual(target.read_bytes(), b"abc")

    def test_member_path_cannot_leave_the_folder(self):
        dest = self.dir / "a" / "tfda"
        for name in ("../../evil.csv", "/tmp/tfda_evil.csv", "..\\evil.csv"):
            dl.extract(self.zip((name, b"abc")), dest)
        self.assertEqual({p.relative_to(self.dir).as_posix()
                          for p in self.dir.rglob("*") if p.is_file()},
                         {"in.zip", "a/tfda/tfda_2026-10-05.csv"})

    def test_refuses_other_contents(self):
        for members in ((), (("a.txt", b""),),
                        (("a.csv", b""), ("b.csv", b""))):
            with self.assertRaisesRegex(ValueError, "exactly one"):
                dl.extract(self.zip(*members), self.dir)

    def test_refuses_an_unset_date(self):
        for when in ((1980, 1, 1, 0, 0, 0), (1980, 0, 0, 0, 0, 0)):
            path = self.zip(("a.csv", b"abc"), when=when)
            with self.assertRaisesRegex(ValueError, "release date"):
                dl.extract(path, self.dir)

    def test_size_limits_leave_nothing_behind(self):
        dest = self.dir / "tfda"
        with mock.patch.object(dl, "MAX_CSV", 10):
            with self.assertRaisesRegex(ValueError, "larger than"):
                dl.extract(self.zip(("a.csv", b"x" * 11)), dest)
        self.assertEqual(list(dest.iterdir()), [])
        with self.assertRaisesRegex(ValueError, "larger than"):
            dl.copy_limited(io.BytesIO(b"x" * 11), self.dir / "z", 10, "zip")

    def test_damaged_zip(self):
        path = self.zip(("a.csv", b"abc" * 1000))
        path.write_bytes(path.read_bytes()[:-30])
        with self.assertRaises(zipfile.BadZipFile):
            dl.extract(path, self.dir)

    def test_https_and_host_only(self):
        for url in ("http://data.fda.gov.tw/x", "https://example.org/x",
                    "https://data.fda.gov.tw.example.org/x", "file:///etc/hosts"):
            with self.assertRaisesRegex(ValueError, "refusing"):
                dl.download(url, self.dir / "x")
            with self.assertRaisesRegex(ValueError, "refusing"):
                dl.SameHostRedirect().redirect_request(
                    None, None, 302, "", {}, url)
        dl.check_url(dl.URL)

    def test_failure_is_an_error_message(self):
        for error in (OSError("reset"), dl.http.client.IncompleteRead(b""),
                      dl.zlib.error("bad data"), RuntimeError("encrypted")):
            with mock.patch.object(dl, "download", side_effect=error), \
                    mock.patch.object(sys, "argv", ["x", "--output",
                                                    str(self.dir)]):
                with self.assertRaises(SystemExit) as ctx:
                    dl.main()
                self.assertIn("--zip", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
