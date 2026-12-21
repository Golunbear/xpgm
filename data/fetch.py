"""Rebuild or audit the fixed sh000001 market sample with Python 3.9+."""
import argparse
import csv
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
from io import StringIO
import json
from pathlib import Path
import time
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
START, END = "2024-01-01", "2026-12-18"
SINA = "https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData?symbol=sh000001&scale=240&ma=no&datalen=1023"
TENCENT = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sh000001,day,{}-01-01,{},320,"
CSI = "https://www.csindex.com.cn/csindex-home/perf/index-perf?indexCode=000001&startDate=20240102&endDate=20261218"
URLS = {"sina": SINA, "csi": CSI, **{f"tencent_{y}": TENCENT.format(
    y, f"{y}-12-31" if y != 2026 else END) for y in range(2024, 2027)}}
# Calendar notices are linked in README.md. Includes weekends within each holiday.
CLOSED = {
    2024: ["0101-0101", "0209-0217", "0404-0406", "0501-0505", "0610-0610", "0915-0917", "1001-1007"],
    2025: ["0101-0101", "0128-0204", "0404-0406", "0501-0505", "0531-0602", "1001-1008"],
    2026: ["0101-0103", "0215-0223", "0404-0406", "0501-0505", "0619-0621", "0925-0927", "1001-1007"],
}
FIELDS = ["date", "open", "high", "low", "close", "volume"]


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def sessions():
    day = date.fromisoformat(START)
    while day <= date.fromisoformat(END):
        mmdd = day.strftime("%m%d")
        if day.weekday() < 5 and not any(
            x[:4] <= mmdd <= x[-4:] for x in CLOSED[day.year]
        ):
            yield day.isoformat()
        day += timedelta(days=1)


def get(url):
    for delay in (0, 1, 3):
        time.sleep(delay)
        try:
            with urlopen(Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=20) as response:
                return json.load(response)
        except (OSError, ValueError):
            if delay == 3:
                raise


def snapshot():
    source = {"urls": URLS}
    for key, url in URLS.items():
        data = get(url)
        if key == "sina":
            source[key] = [r for r in data if START <= r["day"] <= END]
        elif key == "csi":
            require(data["success"] is True, "CSI request failed")
            source[key] = [{k: r[k] for k in ("tradeDate", "indexCode", "open", "high", "low",
                                               "close", "tradingVol", "changePct")}
                           for r in data["data"]]
        else:
            require(data["code"] == 0, f"{key} request failed")
            source[key] = data["data"]["sh000001"]["day"]
    source["retrieved_at"] = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")
    return source


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(obj):
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()


def build(s):
    require(s["urls"] == URLS, "unexpected feed")
    days = list(sessions())
    sina = s["sina"]
    tx = [r for y in sorted(CLOSED) for r in s[f"tencent_{y}"]]
    require([r["day"] for r in sina] == days, "Sina calendar mismatch")
    require([r[0] for r in tx] == days, "Tencent calendar mismatch")
    require([r["tradeDate"] for r in s["csi"]] == [d.replace("-", "") for d in days],
            "CSI calendar mismatch")
    buf = StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(FIELDS)
    max_gap = {col: Decimal(0) for col in FIELDS[1:5]}
    max_csi_gap = dict(max_gap)
    for r, q, ref in zip(sina, tx, s["csi"]):
        d = r["day"]
        o, h, l, c = [Decimal(r[col]) for col in FIELDS[1:5]]
        volume = int(r["volume"])
        require(0 < l <= min(o, c) <= max(o, c) <= h, d + " invalid OHLC")
        require(volume > 0 and volume == 100 * Decimal(q[5]), d + " volume mismatch")
        require(ref["indexCode"] == "000001" and ref["tradingVol"] == volume,
                d + " CSI index/volume mismatch")
        for col, idx in zip(FIELDS[1:5], (1, 3, 4, 2)):
            gap = abs(Decimal(r[col]) - Decimal(q[idx]))
            require(gap <= Decimal("0.005"), d + " " + col + " mismatch")
            max_gap[col] = max(max_gap[col], gap)
            csi_gap = abs(Decimal(r[col]) - Decimal(str(ref[col])))
            require(csi_gap <= Decimal("0.005"), d + " CSI " + col + " mismatch")
            max_csi_gap[col] = max(max_csi_gap[col], csi_gap)
        writer.writerow([d, o, h, l, c, volume])
    data = buf.getvalue().encode()
    report = {
        "symbol": "sh000001", "start": days[0], "end": days[-1], "rows": len(days),
        "rows_by_year": {str(y): sum(d.startswith(str(y)) for d in days) for y in CLOSED},
        "max_abs_sina_minus_tencent_points": {k: str(v) for k, v in max_gap.items()},
        "max_abs_sina_minus_csi_points": {k: str(v) for k, v in max_csi_gap.items()},
        "exact_volume_matches_after_unit_conversion": len(days),
        "trading_calendar": "SSE", "as_of": s["retrieved_at"],
        "sha256": {"daily.csv": sha(data), "source_rows.json": sha(encode(s))},
    }
    return data, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", help="Fetch fresh quotes to a NEW directory")
    parser.add_argument("--directory", type=Path, default=HERE)
    opts = parser.parse_args()
    folder = opts.directory
    src, daily, audit = [folder / p for p in ("source_rows.json", "daily.csv", "validation.json")]
    if opts.download:
        if any(f.exists() for f in (src, daily, audit)):
            parser.error("Refusing to overwrite an existing sample. Specify a new --directory.")
        s = snapshot()
        data, report = build(s)
        folder.mkdir(exist_ok=True, parents=True)
        for f, payload in ((src, encode(s)), (daily, data), (audit, encode(report))):
            with f.open("xb") as file:
                file.write(payload)
    else:
        raw = src.read_bytes()
        s = json.loads(raw)
        data, report = build(s)
        require(sha(raw) == report["sha256"]["source_rows.json"], "source file bytes differ")
        require(data == daily.read_bytes(), "daily.csv differs")
        require(report == json.loads(audit.read_bytes()), "validation.json differs")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
