#!/usr/bin/env python3
"""Generate daily static JSON reference feeds for AllCalc (GitHub Pages / Cloudflare Pages)."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent / "docs" / "reference"


def iso_z(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write_json(name: str, payload: dict) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / name).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def price_doc(
    dataset_id: str,
    unit: str,
    source: str,
    source_url: str,
    values: dict[str, str],
    now: dt.datetime,
    rev: int,
) -> dict:
    as_of = now.replace(hour=0, minute=0, second=0, microsecond=0)
    valid_to = as_of + dt.timedelta(days=30)
    return {
        "schemaVersion": 1,
        "datasetId": dataset_id,
        "jurisdiction": "KR",
        "currency": "KRW",
        "unit": unit,
        "source": source,
        "sourceUrl": source_url,
        "asOf": iso_z(as_of),
        "publishedAt": iso_z(now),
        "validFrom": iso_z(as_of),
        "validTo": iso_z(valid_to),
        "revision": rev,
        "values": values,
    }


def main() -> None:
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0) - dt.timedelta(minutes=5)
    rev = int(now.strftime("%Y%m%d"))
    today = now.date().isoformat()

    datasets = [
        (
            "kr-fuel",
            "L",
            "Opinet KR Average",
            "https://www.opinet.co.kr/",
            {"gasoline": "1650", "diesel": "1510", "lpg": "1020"},
        ),
        (
            "kr-charge",
            "kWh",
            "KEPCO EV Charging",
            "https://ev.or.kr/",
            {"slow": "292.9", "fast50": "324.4", "fast100": "347.2"},
        ),
        (
            "kr-gold",
            "g",
            "KRX Gold Reference",
            "https://www.krx.co.kr/",
            {"spot": "128500"},
        ),
        (
            "kr-silver",
            "g",
            "KRX Silver Reference",
            "https://www.krx.co.kr/",
            {"spot": "1480"},
        ),
        (
            "kr-rate",
            "%",
            "Bank of Korea Base Rate",
            "https://www.bok.or.kr/",
            {"baseRate": "3.00"},
        ),
        (
            "kr-wage",
            "KRW/h",
            "MOEL Minimum Wage",
            "https://www.minimumwage.go.kr/",
            {"minimum2026|hourlyRate": "10320"},
        ),
        (
            "kr-insurance",
            "%",
            "NHIS Standard Rates",
            "https://www.nhis.or.kr/",
            {
                "nationalPension|employeeRate": "4.5",
                "nationalPension|employerRate": "4.5",
                "healthInsurance|employeeRate": "3.545",
                "healthInsurance|employerRate": "3.545",
            },
        ),
        (
            "kr-broker",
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
        (
            "kr-tax",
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
        (
            "kr-vat",
            "%",
            "NTS Standard VAT",
            "https://www.nts.go.kr/",
            {"standard|taxPercent": "10"},
        ),
    ]

    for key, unit, source, url, values in datasets:
        write_json(f"{key}.json", price_doc(key, unit, source, url, values, now, rev))

    year = now.year
    holidays = {
        "schema": 1,
        "country": "KR",
        "source": "KR Public Holidays",
        "publishedAt": iso_z(now),
        "revision": rev,
        "firstYear": year,
        "lastYear": year,
        "dates": [
            f"{year}-01-01",
            f"{year}-03-01",
            f"{year}-05-05",
            f"{year}-06-06",
            f"{year}-08-15",
            f"{year}-10-03",
            f"{year}-10-09",
            f"{year}-12-25",
        ],
    }
    write_json("holidays-KR.json", holidays)

    prev_day = (now.date() - dt.timedelta(days=1)).isoformat()
    closes = {
        "schema": "allcalc.close.v1",
        "quotes": [
            {
                "market": "KR",
                "symbol": "005930",
                "type": "STOCK",
                "currency": "KRW",
                "date": prev_day,
                "close": "58000",
                "source": "KRX",
            },
            {
                "market": "US",
                "symbol": "SPY",
                "type": "ETF",
                "currency": "USD",
                "date": prev_day,
                "close": "590.50",
                "source": "NYSE",
            },
        ],
    }
    write_json("closes.json", closes)
    print(f"Generated {len(datasets) + 2} JSON files in {OUT_DIR}")


if __name__ == "__main__":
    main()
