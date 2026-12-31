#!/usr/bin/env python3
from __future__ import annotations

import datetime as dt
import json
import shutil
import time
import urllib.request
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
DOCS_DIR = ROOT / "docs"
OUT_DIR = DOCS_DIR / "reference"

FX_URL = "https://api.frankfurter.dev/v2/rates?base=USD&quotes=KRW"
METAL_URL = "https://api.gold-api.com/price/{}"
HOLIDAY_URL = "https://date.nager.at/api/v3/PublicHolidays/{}/KR"
YAHOO_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{}?interval=1d&range=7d"

TROY_OZ_G = Decimal("31.1034768")

STOCK_SYMBOLS = [
    ("KR", "005930", "005930.KS", "STOCK", "KRW"),
    ("KR", "000660", "000660.KS", "STOCK", "KRW"),
    ("KR", "035420", "035420.KS", "STOCK", "KRW"),
    ("KR", "069500", "069500.KS", "ETF", "KRW"),
    ("US", "SPY", "SPY", "ETF", "USD"),
    ("US", "QQQ", "QQQ", "ETF", "USD"),
    ("US", "AAPL", "AAPL", "STOCK", "USD"),
    ("US", "MSFT", "MSFT", "STOCK", "USD"),
    ("US", "NVDA", "NVDA", "STOCK", "USD"),
]

STATUTORY_SCHEDULES: dict[str, dict[int, tuple[str, str, str, dict[str, str]]]] = {
    "kr-wage": {
        2026: (
            "KRW/h",
            "MOEL Minimum Wage 2026",
            "https://www.minimumwage.go.kr/",
            {
                "minimum2026|hourlyRate": "10320",
            },
        ),
        2027: (
            "KRW/h",
            "MOEL Minimum Wage 2027",
            "https://www.minimumwage.go.kr/",
            {
                "minimum2027|hourlyRate": "10700",
            },
        ),
    },
    "kr-insurance": {
        2026: (
            "%",
            "NHIS & NPS Standard Rates 2026",
            "https://www.nhis.or.kr/",
            {
                "nationalPension|employeeRate": "4.75",
                "nationalPension|employerRate": "4.75",
                "healthInsurance|employeeRate": "3.595",
                "healthInsurance|employerRate": "3.595",
            },
        ),
        2027: (
            "%",
            "NHIS & NPS Standard Rates 2027",
            "https://www.nhis.or.kr/",
            {
                "nationalPension|employeeRate": "5.0",
                "nationalPension|employerRate": "5.0",
                "healthInsurance|employeeRate": "3.595",
                "healthInsurance|employerRate": "3.595",
            },
        ),
    },
    "kr-fuel": {
        2026: (
            "L",
            "KR Reference Baseline",
            "https://www.opinet.co.kr/",
            {
                "gasoline": "1650",
                "diesel": "1510",
                "lpg": "1020",
            },
        ),
    },
    "kr-charge": {
        2026: (
            "kWh",
            "KR Reference Baseline",
            "https://ev.or.kr/",
            {
                "slow": "292.9",
                "fast50": "324.4",
                "fast100": "347.2",
            },
        ),
    },
    "kr-rate": {
        2026: (
            "%",
            "KR Reference Baseline",
            "https://www.bok.or.kr/",
            {
                "baseRate": "3.00",
            },
        ),
    },
    "kr-broker": {
        2026: (
            "KRW+%",
            "KR Realty Brokerage Cap",
            "https://www.law.go.kr/",
            {
                "under50m|min": "0",
                "under50m|max": "50000000",
                "under50m|brokerPercent": "0.6",
                "under50m|maxFee": "250000",
                "under200m|min": "50000000",
                "under200m|max": "200000000",
                "under200m|brokerPercent": "0.5",
                "under200m|maxFee": "800000",
            },
        ),
    },
    "kr-tax": {
        2026: (
            "KRW+%",
            "NTS Income Tax Brackets",
            "https://www.nts.go.kr/",
            {
                "bracket1|min": "0",
                "bracket1|max": "14000000",
                "bracket1|threshold": "0",
                "bracket1|baseTax": "0",
                "bracket1|marginalRate": "6",
                "bracket2|min": "14000000",
                "bracket2|max": "50000000",
                "bracket2|threshold": "14000000",
                "bracket2|baseTax": "840000",
                "bracket2|marginalRate": "15",
            },
        ),
    },
    "kr-vat": {
        2026: (
            "%",
            "NTS Standard VAT",
            "https://www.nts.go.kr/",
            {
                "standard|taxPercent": "10",
            },
        ),
    },
}


def iso_z(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def kst_year_start_utc(year: int) -> str:
    return iso_z(dt.datetime(year, 1, 1, 0, 0, 0, tzinfo=ZoneInfo("Asia/Seoul")))


def fetch_json(url: str) -> Any:
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "Mozilla/5.0 (AllCalc-ReferenceFeed/1.0)"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                if resp.status != 200: raise RuntimeError(f"HTTP {resp.status}")
                return json.loads(resp.read().decode("utf-8-sig"))
        except Exception:
            if attempt == 2: raise
            time.sleep(2 ** (attempt + 1))


def write_json(name: str, payload: dict[str, Any]) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / name).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def fetch_usdkrw() -> Decimal:
    rows = fetch_json(FX_URL)
    if not isinstance(rows, list) or not rows: raise ValueError("Empty FX response")
    rate = Decimal(str(rows[0]["rate"]))
    if rate <= 0: raise ValueError(f"Invalid USD/KRW rate: {rate}")
    return rate


def fetch_metal_krw_per_gram(symbol: str, usdkrw: Decimal, published_utc: dt.datetime, run_utc: dt.datetime) -> tuple[str, str, str]:
    data = fetch_json(METAL_URL.format(symbol))
    usd_oz = Decimal(str(data["price"]))
    if usd_oz <= 0: raise ValueError(f"Invalid {symbol} price")
    krw_g = (usd_oz * usdkrw / TROY_OZ_G).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    raw_ts = data.get("updatedAt", iso_z(published_utc))
    observed = dt.datetime.fromisoformat(raw_ts.replace("Z", "+00:00")).astimezone(dt.timezone.utc)
    observed = min(observed, published_utc).replace(microsecond=0)
    valid_to_dt = min(published_utc + dt.timedelta(days=7), observed + dt.timedelta(days=7))
    if valid_to_dt <= run_utc: raise ValueError(f"Stale {symbol} price")
    return format(krw_g, ".2f"), iso_z(observed), iso_z(valid_to_dt)


def fetch_holidays(first_year: int, now: dt.datetime, rev: int) -> dict[str, Any]:
    dates: set[str] = set()
    years = [first_year, first_year + 1]
    for y in years:
        try:
            rows = fetch_json(HOLIDAY_URL.format(y))
            for row in rows:
                d = str(row["date"])
                if d.startswith(f"{y}-"): dates.add(d)
        except Exception: pass
    for y in years:
        if not any(d.startswith(f"{y}-") for d in dates):
            for md in ("01-01", "03-01", "05-05", "06-06", "08-15", "10-03", "10-09", "12-25"):
                dates.add(f"{y}-{md}")
    return {"schema": 1, "country": "KR", "source": "Nager.Date KR Public Holidays", "publishedAt": iso_z(now), "revision": rev, "firstYear": years[0], "lastYear": years[-1], "dates": sorted(dates)}


def fetch_closes(run_utc: dt.datetime) -> dict[str, Any]:
    kst = ZoneInfo("Asia/Seoul")
    ny = ZoneInfo("America/New_York")
    quotes: list[dict[str, str]] = []
    for market, symbol, yahoo_sym, kind, currency in STOCK_SYMBOLS:
        try:
            data = fetch_json(YAHOO_URL.format(yahoo_sym))
            res = data["chart"]["result"][0]
            timestamps = res.get("timestamp") or []
            closes = res["indicators"]["quote"][0].get("close") or []
            tz = kst if market == "KR" else ny
            today_local = run_utc.astimezone(tz).date()
            chosen: tuple[str, str] | None = None
            for ts, cl in zip(reversed(timestamps), reversed(closes)):
                if cl is None: continue
                bar_date = dt.datetime.fromtimestamp(int(ts), tz=tz).date()
                if bar_date < today_local:
                    dec = Decimal(str(cl))
                    if dec > 0:
                        q_str = str(dec.quantize(Decimal("1"), rounding=ROUND_HALF_UP)) if currency == "KRW" else format(dec.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), ".2f")
                        chosen = (bar_date.isoformat(), q_str)
                        break
            if chosen is not None:
                quotes.append({"market": market, "symbol": symbol, "type": kind, "currency": currency, "date": chosen[0], "close": chosen[1], "source": "Yahoo Finance"})
        except Exception: continue
    if not quotes: raise RuntimeError("Failed to fetch any real stock close quotes")
    return {"schema": "allcalc.close.v1", "quotes": quotes}


def price_doc(dataset_id, unit, source, source_url, values, as_of, valid_from, valid_to, now, rev):
    return {"schemaVersion": 1, "datasetId": dataset_id, "jurisdiction": "KR", "currency": "KRW", "unit": unit, "source": source, "sourceUrl": source_url, "asOf": as_of, "publishedAt": iso_z(now), "validFrom": valid_from, "validTo": valid_to, "revision": rev, "values": values}


def resolve_for_year(
    schedule: dict[int, tuple[str, str, str, dict[str, str]]],
    kst_year: int,
    *,
    published_utc: dt.datetime | None = None,
) -> tuple[str, str, str, dict[str, str], str, str, str]:
    """Resolve the latest effective schedule and its KST validity window."""
    if published_utc is None:
        published_utc = dt.datetime.now(dt.timezone.utc)

    try:
        active_year = max(y for y in schedule if y <= kst_year)
    except ValueError:
        raise ValueError(
            f"No schedule effective on or before KST year {kst_year}"
        ) from None

    unit, source, source_url, values = schedule[active_year]

    as_of = min(kst_year_start_utc(active_year), iso_z(published_utc))
    valid_from = as_of
    valid_to = kst_year_start_utc(kst_year + 1)

    return unit, source, source_url, values, as_of, valid_from, valid_to


def main() -> None:
    run_utc = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    published_utc = run_utc - dt.timedelta(minutes=2)
    kst_year = run_utc.astimezone(ZoneInfo("Asia/Seoul")).year
    rev = int(run_utc.strftime("%Y%m%d"))

    usdkrw = fetch_usdkrw()
    gold_krw, gold_asof, gold_valid_to = fetch_metal_krw_per_gram(
        "XAU", usdkrw, published_utc, run_utc
    )
    silver_krw, silver_asof, silver_valid_to = fetch_metal_krw_per_gram(
        "XAG", usdkrw, published_utc, run_utc
    )
    write_json(
        "kr-gold.json",
        price_doc(
            "kr-gold", "g", "Gold-API / Frankfurter",
            "https://api.gold-api.com/price/XAU", {"spot": gold_krw},
            gold_asof, gold_asof, gold_valid_to, published_utc, rev,
        ),
    )
    write_json(
        "kr-silver.json",
        price_doc(
            "kr-silver", "g", "Gold-API / Frankfurter",
            "https://api.gold-api.com/price/XAG", {"spot": silver_krw},
            silver_asof, silver_asof, silver_valid_to, published_utc, rev,
        ),
    )

    for dataset_id, schedule in STATUTORY_SCHEDULES.items():
        unit, source, source_url, values, as_of, valid_from, valid_to = (
            resolve_for_year(
                schedule,
                kst_year,
                published_utc=published_utc,
            )
        )

        write_json(
            f"{dataset_id}.json",
            price_doc(
                dataset_id,
                unit,
                source,
                source_url,
                values,
                as_of,
                valid_from,
                valid_to,
                published_utc,
                rev,
            ),
        )

    write_json("holidays-KR.json", fetch_holidays(kst_year, published_utc, rev))
    write_json("closes.json", fetch_closes(run_utc))

    if (ROOT / "privacy.html").is_file():
        DOCS_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / "privacy.html", DOCS_DIR / "privacy.html")


if __name__ == "__main__":
    main()
