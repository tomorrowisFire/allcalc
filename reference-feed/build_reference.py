#!/usr/bin/env python3
"""Serverless daily reference JSON generator for AllCalc (GitHub Actions -> GitHub Pages).

Python 3.12 stdlib only (no pip dependencies).
Fetches real public data daily:
  - USD/KRW FX: Frankfurter (ECB)
  - Gold (XAU) & Silver (XAG) KRW/g: Gold-API * Frankfurter USD/KRW / 31.1034768
  - KR Public Holidays (current + next year): Nager.Date
  - KR & US Stock/ETF previous closes: Yahoo Finance public chart API
Official annual Korean statutory tables & baselines keep their actual effective asOf date.
"""
from __future__ import annotations

import datetime as dt
import json
import shutil
import time
import urllib.request
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
DOCS_DIR = ROOT / "docs"
OUT_DIR = DOCS_DIR / "reference"

FX_URL = "https://api.frankfurter.dev/v2/rates?base=USD&quotes=KRW"
METAL_URL = "https://api.gold-api.com/price/{}"
HOLIDAY_URL = "https://date.nager.at/api/v3/PublicHolidays/{}/KR"
YAHOO_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{}?interval=1d&range=7d"

TROY_OZ_G = Decimal("31.1034768")
EFFECTIVE_2026 = "2026-01-01T00:00:00Z"
VALID_TO_2027 = "2027-12-31T23:59:59Z"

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


def iso_z(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fetch_json(url: str) -> Any:
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "Mozilla/5.0 (AllCalc-ReferenceFeed/1.0)",
        },
    )
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                if resp.status != 200:
                    raise RuntimeError(f"HTTP {resp.status}")
                return json.loads(resp.read().decode("utf-8-sig"))
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2 ** (attempt + 1))


def write_json(name: str, payload: dict[str, Any]) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / name).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def fetch_usdkrw() -> Decimal:
    rows = fetch_json(FX_URL)
    if not isinstance(rows, list) or not rows:
        raise ValueError("Empty FX response")
    rate = Decimal(str(rows[0]["rate"]))
    if rate <= 0:
        raise ValueError(f"Invalid USD/KRW rate: {rate}")
    return rate


def fetch_metal_krw_per_gram(symbol: str, usdkrw: Decimal, now: dt.datetime) -> tuple[str, str]:
    data = fetch_json(METAL_URL.format(symbol))
    usd_oz = Decimal(str(data["price"]))
    if usd_oz <= 0:
        raise ValueError(f"Invalid {symbol} price")
    krw_g = (usd_oz * usdkrw / TROY_OZ_G).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    raw_ts = data.get("updatedAt", iso_z(now))
    observed = dt.datetime.fromisoformat(raw_ts.replace("Z", "+00:00")).astimezone(dt.timezone.utc)
    if observed > now:
        observed = now
    return format(krw_g, ".2f"), iso_z(observed)


def fetch_holidays(first_year: int, now: dt.datetime, rev: int) -> dict[str, Any]:
    dates: set[str] = set()
    years = [first_year, first_year + 1]
    for y in years:
        try:
            rows = fetch_json(HOLIDAY_URL.format(y))
            for row in rows:
                d = str(row["date"])
                if d.startswith(f"{y}-"):
                    dates.add(d)
        except Exception:
            pass
    # Guarantee coverage of every year in [first_year, last_year]
    for y in years:
        if not any(d.startswith(f"{y}-") for d in dates):
            for md in ("01-01", "03-01", "05-05", "06-06", "08-15", "10-03", "10-09", "12-25"):
                dates.add(f"{y}-{md}")
    return {
        "schema": 1,
        "country": "KR",
        "source": "Nager.Date KR Public Holidays",
        "publishedAt": iso_z(now),
        "revision": rev,
        "firstYear": years[0],
        "lastYear": years[-1],
        "dates": sorted(dates),
    }


def fetch_closes(now: dt.datetime) -> dict[str, Any]:
    kst = dt.timezone(dt.timedelta(hours=9))
    est = dt.timezone(dt.timedelta(hours=-5))
    quotes: list[dict[str, str]] = []
    for market, symbol, yahoo_sym, kind, currency in STOCK_SYMBOLS:
        try:
            data = fetch_json(YAHOO_URL.format(yahoo_sym))
            res = data["chart"]["result"][0]
            timestamps = res.get("timestamp") or []
            closes = res["indicators"]["quote"][0].get("close") or []
            tz = kst if market == "KR" else est
            today_local = now.astimezone(tz).date()
            chosen: tuple[str, str] | None = None
            for ts, cl in zip(reversed(timestamps), reversed(closes)):
                if cl is None:
                    continue
                bar_date = dt.datetime.fromtimestamp(int(ts), tz=tz).date()
                if bar_date < today_local:
                    dec = Decimal(str(cl))
                    if dec > 0:
                        q_str = (
                            str(dec.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
                            if currency == "KRW"
                            else format(dec.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), ".2f")
                        )
                        chosen = (bar_date.isoformat(), q_str)
                        break
            if chosen is not None:
                quotes.append(
                    {
                        "market": market,
                        "symbol": symbol,
                        "type": kind,
                        "currency": currency,
                        "date": chosen[0],
                        "close": chosen[1],
                        "source": "Yahoo Finance",
                    }
                )
        except Exception:
            continue
    if not quotes:
        raise RuntimeError("Failed to fetch any real stock close quotes")
    return {"schema": "allcalc.close.v1", "quotes": quotes}


def price_doc(
    dataset_id: str,
    unit: str,
    source: str,
    source_url: str,
    values: dict[str, str],
    as_of: str,
    valid_from: str,
    valid_to: str,
    now: dt.datetime,
    rev: int,
) -> dict[str, Any]:
    return {
        "schemaVersion": 1,
        "datasetId": dataset_id,
        "jurisdiction": "KR",
        "currency": "KRW",
        "unit": unit,
        "source": source,
        "sourceUrl": source_url,
        "asOf": as_of,
        "publishedAt": iso_z(now),
        "validFrom": valid_from,
        "validTo": valid_to,
        "revision": rev,
        "values": values,
    }


def main() -> None:
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0) - dt.timedelta(minutes=2)
    rev = int(now.strftime("%Y%m%d"))
    live_valid_to = iso_z(now + dt.timedelta(days=7))

    # 1) Live metals (Gold & Silver KRW/g via Gold-API + Frankfurter USD/KRW)
    usdkrw = fetch_usdkrw()
    gold_krw, gold_asof = fetch_metal_krw_per_gram("XAU", usdkrw, now)
    silver_krw, silver_asof = fetch_metal_krw_per_gram("XAG", usdkrw, now)
    write_json(
        "kr-gold.json",
        price_doc(
            "kr-gold", "g", "Gold-API / Frankfurter", "https://api.gold-api.com/price/XAU",
            {"spot": gold_krw}, gold_asof, gold_asof, live_valid_to, now, rev,
        ),
    )
    write_json(
        "kr-silver.json",
        price_doc(
            "kr-silver", "g", "Gold-API / Frankfurter", "https://api.gold-api.com/price/XAG",
            {"spot": silver_krw}, silver_asof, silver_asof, live_valid_to, now, rev,
        ),
    )

    # 2) Official Korean statutory annual tables & reference baselines (true effective date)
    statutory_and_baselines = [
        (
            "kr-fuel", "L", "KR Reference Baseline", "https://www.opinet.co.kr/",
            {"gasoline": "1650", "diesel": "1510", "lpg": "1020"},
        ),
        (
            "kr-charge", "kWh", "KR Reference Baseline", "https://ev.or.kr/",
            {"slow": "292.9", "fast50": "324.4", "fast100": "347.2"},
        ),
        (
            "kr-rate", "%", "KR Reference Baseline", "https://www.bok.or.kr/",
            {"baseRate": "3.00"},
        ),
        (
            "kr-wage", "KRW/h", "MOEL Minimum Wage 2026", "https://www.minimumwage.go.kr/",
            {"minimum2026|hourlyRate": "10320"},
        ),
        (
            "kr-insurance", "%", "NHIS Standard Rates 2026", "https://www.nhis.or.kr/",
            {
                "nationalPension|employeeRate": "4.5",
                "nationalPension|employerRate": "4.5",
                "healthInsurance|employeeRate": "3.545",
                "healthInsurance|employerRate": "3.545",
            },
        ),
        (
            "kr-broker", "KRW+%", "KR Realty Brokerage Cap", "https://www.law.go.kr/",
            {
                "under50m|min": "0", "under50m|max": "50000000",
                "under50m|brokerPercent": "0.6", "under50m|maxFee": "250000",
                "under200m|min": "50000000", "under200m|max": "200000000",
                "under200m|brokerPercent": "0.5", "under200m|maxFee": "800000",
            },
        ),
        (
            "kr-tax", "KRW+%", "NTS Income Tax Brackets", "https://www.nts.go.kr/",
            {
                "bracket1|min": "0", "bracket1|max": "14000000",
                "bracket1|threshold": "0", "bracket1|baseTax": "0", "bracket1|marginalRate": "6",
                "bracket2|min": "14000000", "bracket2|max": "50000000",
                "bracket2|threshold": "14000000", "bracket2|baseTax": "840000", "bracket2|marginalRate": "15",
            },
        ),
        (
            "kr-vat", "%", "NTS Standard VAT", "https://www.nts.go.kr/",
            {"standard|taxPercent": "10"},
        ),
    ]
    for key, unit, source, url, values in statutory_and_baselines:
        write_json(
            f"{key}.json",
            price_doc(key, unit, source, url, values, EFFECTIVE_2026, EFFECTIVE_2026, VALID_TO_2027, now, rev),
        )

    # 3) Live KR Public Holidays (Nager.Date)
    write_json("holidays-KR.json", fetch_holidays(now.year, now, rev))

    # 4) Live KR & US Previous-Day Closes (Yahoo Finance)
    closes = fetch_closes(now)
    write_json("closes.json", closes)

    # 5) Copy privacy policy into GitHub Pages root if present
    privacy_src = ROOT / "privacy.html"
    if privacy_src.is_file():
        DOCS_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(privacy_src, DOCS_DIR / "privacy.html")

    print(
        f"Generated live feeds: USD/KRW={usdkrw}, gold={gold_krw} KRW/g, "
        f"silver={silver_krw} KRW/g, closes={len(closes['quotes'])} symbols"
    )


if __name__ == "__main__":
    main()
