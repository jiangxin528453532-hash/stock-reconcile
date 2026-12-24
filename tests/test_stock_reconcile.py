import csv
from decimal import Decimal
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from stock_reconcile import read_inventory, reconcile, write_report, InputError

SCRIPT = Path(__file__).resolve().parents[1] / "stock_reconcile.py"
HEADER = "store,sku,quantity\n"


class ReconcileTests(unittest.TestCase):
    def setUp(self):
        context = tempfile.TemporaryDirectory()
        self.addCleanup(context.cleanup)
        self.base = Path(context.name)

    def fixture(self, name, content):
        path = self.base / name
        path.write_bytes(content.encode("utf-8"))
        return path

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), *(str(arg) for arg in args)],
            capture_output=True, encoding="utf-8", check=False,
        )

    def test_precise_signed_decimal_and_missing_statuses(self):
        expected = self.fixture("expected.csv", HEADER +
                                "Store,001,0.10\nStore,002,0\nStore,004,-0.10\n")
        actual = self.fixture("actual.csv", HEADER +
                              "Store,001,0.30\nStore,003,0\nStore,004,-0.10\n")
        found = list(reconcile(read_inventory(expected), read_inventory(actual)))
        self.assertEqual(found, [
            ("Store", "001", Decimal("0.1"), Decimal("0.3"), Decimal("0.2"), "changed"),
            ("Store", "002", Decimal(0), Decimal(0), Decimal(0), "only_expected"),
            ("Store", "003", Decimal(0), Decimal(0), Decimal(0), "only_actual"),
            ("Store", "004", Decimal("-0.1"), Decimal("-0.1"), Decimal(0), "match"),
        ])

    def test_large_quantities_subtract_exactly(self):
        expected = {("s", "sku"): Decimal("999999999999999999.999999999999")}
        actual = {("s", "sku"): Decimal("999999999999999999.999999999998")}
        row = next(reconcile(expected, actual))
        self.assertEqual(row[4], Decimal("-0.000000000001"))

    def test_sum_requires_opt_in(self):
        path = self.fixture("duplicates.csv", HEADER + "s,0001,0.1\ns,0001,0.2\n")
        with self.assertRaisesRegex(InputError, "duplicate"):
            read_inventory(path)
        self.assertEqual(read_inventory(path, "sum"), {("s", "0001"): Decimal("0.3")})

    def test_bom_and_noncanonical_column_order(self):
        path = self.fixture("bom.csv", "\ufeffquantity,sku,store\n2.1, 001 , 店铺01 \n")
        self.assertEqual(read_inventory(path), {("店铺01", "001"): Decimal("2.1")})

    def test_cli_unicode_stdout(self):
        expected = self.fixture("expected.csv", HEADER + "店铺,商品,1\n")
        actual = self.fixture("actual.csv", HEADER + "店铺,商品,2\n")
        result = self.cli(expected, actual)
        self.assertEqual(result.returncode, 0, result.stderr)
        row = next(csv.DictReader(io.StringIO(result.stdout)))
        self.assertEqual((row["store"], row["sku"]), ("店铺", "商品"))

    def test_invalid_rows_fail(self):
        invalid = [
            ("extra column", HEADER + "x,y,1,extra\n"),
            ("missing column", HEADER + "x,y\n"),
            ("duplicate header", "store,sku,sku\na,b,3\n"),
            ("extra header", "store,sku,quantity,notes\na,b,1,c\n"),
            ("wrong header", "store,SKU,quantity\na,b,1\n"),
            ("empty key", HEADER + "x, ,1\n"),
            ("invalid amount", HEADER + "x,y,1e3\n"),
            ("nan", HEADER + "x,y,NaN\n"),
            ("infinity", HEADER + "x,y,Infinity\n"),
            ("too wide", HEADER + "x,y,1234567890123456789\n"),
            ("too precise", HEADER + "x,y,1.1234567890123\n"),
            ("broken quote", HEADER + 'x,"unfinished,1\n'),
            ("control char", HEADER + 'x,"a\tb",1\n'),
            ("empty CSV", ""),
        ]
        for label, content in invalid:
            with self.subTest(label=label):
                with self.assertRaises(InputError):
                    read_inventory(self.fixture("invalid.csv", content))

    def test_formula_protection_and_raw_opt_in(self):
        source = {("=A1", "+1"): Decimal(2)}
        output = io.StringIO()
        write_report(output, reconcile(source, {}))
        row = next(csv.DictReader(io.StringIO(output.getvalue())))
        self.assertEqual((row["store"], row["sku"]), ("'=A1", "'+1"))
        self.assertEqual(row["difference"], "-2")
        output = io.StringIO()
        write_report(output, reconcile(source, {}), raw_keys=True)
        row = next(csv.DictReader(io.StringIO(output.getvalue())))
        self.assertEqual((row["store"], row["sku"]), ("=A1", "+1"))

    def test_cli_example_report(self):
        root = SCRIPT.parent
        target = self.base / "report.csv"
        result = self.cli(root / "examples/expected.csv", root / "examples/actual.csv", "-o", target)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertIn("match=1 changed=2 only_expected=1 only_actual=1", result.stderr)
        with target.open(encoding="utf-8", newline="") as report:
            rows = list(csv.DictReader(report))
        self.assertEqual([row["status"] for row in rows],
                         ["changed", "changed", "only_expected", "only_actual"])
        self.assertEqual([row["difference"] for row in rows], ["-1", "0.25", "0", "1.25"])

    def test_cli_exit_and_matches(self):
        expected = self.fixture("expected.csv", HEADER + "s,1,2\ns,2,4\n")
        actual = self.fixture("actual.csv", HEADER + "s,1,2\ns,2,3\n")
        result = self.cli(expected, actual, "--include-matches", "--fail-on-difference")
        self.assertEqual(result.returncode, 1)
        rows = list(csv.DictReader(io.StringIO(result.stdout)))
        self.assertEqual([row["status"] for row in rows], ["match", "changed"])
        same = self.cli(expected, expected, "--fail-on-difference")
        self.assertEqual(same.returncode, 0)
        self.assertEqual(list(csv.DictReader(io.StringIO(same.stdout))), [])

    def test_cli_does_not_overwrite_or_create_on_invalid_input(self):
        expected = self.fixture("expected.csv", HEADER + "s,x,1\n")
        actual = self.fixture("actual.csv", HEADER + "s,x,2\n")
        original = expected.read_bytes()
        result = self.cli(expected, actual, "-o", expected)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(expected.read_bytes(), original)
        invalid = self.fixture("invalid.csv", HEADER + "s,x,abc\n")
        target = self.base / "new.csv"
        result = self.cli(expected, invalid, "-o", target)
        self.assertEqual(result.returncode, 2)
        self.assertFalse(target.exists())

    def test_header_only_is_valid_empty_inventory(self):
        path = self.fixture("empty.csv", HEADER)
        self.assertEqual(read_inventory(path), {})
        result = self.cli(path, path, "--fail-on-difference")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(len(result.stdout.splitlines()), 1)


if __name__ == "__main__":
    unittest.main()
