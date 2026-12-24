# Stock Reconcile

A small offline Python CLI to compare expected inventory with actual counts across stores.
No dependencies, network requests, accounts, or telemetry. Python 3.10+.

一个使用 Python 标准库的离线库存核对工具，按门店及 SKU 对比账面库存与实盘数量。
无需安装依赖，不上传数据，不联网。

## Quick start / 快速开始

```sh
python3 stock_reconcile.py examples/expected.csv examples/actual.csv -o differences.csv
python3 stock_reconcile.py --help
```

On Windows, replace `python3` with `python` or `py -3`.

Both input files must be UTF-8 CSV (BOM accepted), with exactly three case-sensitive
headers, in any order:

```csv
store,sku,quantity
SAMPLE-01,SKU-001,12
SAMPLE-01,SKU-002,2.50
```

Store/SKU are case-sensitive text, preserving leading zeros and trimming surrounding whitespace.
Quantities are exact signed decimal numbers with up to 18 whole digits and 12 fractional
digits. Decimal separators must be dots; commas, exponents, NaN, and infinity are rejected.
Malformed or duplicate keys fail by default.

两份 CSV 的列名必须为 `store,sku,quantity`，列顺序不限。
门店及 SKU 保留前导零、区分大小写，去掉首尾空白；数量支持精确小数。
默认拒绝重复键、错误列数及非法数值。

### Report / 报表

The report's difference is **actual minus expected**. A missing row is calculated
as zero but is always distinguished from a genuinely present zero by the status:

| status | meaning |
|---|---|
| `changed` | Both files contain the key, quantities differ |
| `only_expected` | Key is missing from actual, even if expected is zero |
| `only_actual` | Key is missing from expected, even if actual is zero |
| `match` | Both sides have the same quantity |

Only discrepancies are written by default. Add `--include-matches` to produce a full report.
Reports are sorted by store, then SKU. Summary counts go to stderr, so stdout is pure CSV.
The tool never overwrites a file; choose a fresh output name, or omit `-o` to print CSV.
An I/O failure may leave an incomplete report; check the exit status.

差额为实盘减账面；缺失记录按零计算但独立标记，因此不会把“未盘点”误判为“库存为零”。
默认仅输出差异；`--include-matches` 包含一致项。
任何既有输出文件不会被覆盖；读写出错需检查退出码。

### Options

- `--duplicates sum`: sum duplicate rows, only when each row is a legitimate separate count.
- `--fail-on-difference`: exit 1 if any quantity difference or missing key is found.
- `--raw-keys`: preserve exact text keys. By default, leading =, +, -, and @ are prefixed
  with a single quote as a precaution against CSV spreadsheet formula interpretation.
  Import identifiers as text (especially those with leading zeros). Never open arbitrary,
  untrusted CSV files in spreadsheet software without precautions.

Exit codes: 0 = successful comparison; 1 = discrepancies when explicitly requested;
2 = invalid input, file, or usage error. When stdout is redirected, validate the exit code
before consuming the resulting CSV.

## Tests / 测试

```sh
python3 -m unittest discover -s tests -v
```

All example rows are synthetic. Your input and output stay on your computer; do not
include real inventory, credentials, or customer data in public issues.

示例均为虚构数据。请勿在公开问题中上传真实库存或个人数据。

MIT licensed. See [LICENSE](LICENSE).
