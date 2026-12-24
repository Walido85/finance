#!/usr/bin/env python3
"""
Twensa Finance — Live Tunisia Financial Data Scraper (Zero-BVMT, Multi-Source Institutional Feed)

Sources (100% real, live, non-BVMT authoritative portals):
1. Tunisie Valeurs (data.tunisievaleurs.com) — Live TUNINDEX, TUNINDEX 20, Session Volume, SICAV/OPCVM NAVs
2. TradingView Institutional Tunisia Feed (scanner.tradingview.com/tunisia/scan) — All listed Tunisian equities
   with official company SVG logos (68/68), OHLC, volume, turnover, market cap, P/E, dividend yield, 52W range, perf, sector
3. Banque Centrale de Tunisie (bct.gov.tn) — Official interbank exchange rates, forward rates, Taux Directeur,
   daily TM, historical monthly TMM (36 months), Net Foreign Reserves (MD & import days), Treasury bills,
   Tourism receipts, Workers' remittances (TRE), External debt service
4. Floussify (floussify.com) — Live daily Buy/Sell cash rates + official bank & exchange bureau logos across 12 currencies
5. INS Tunisia (ins.tn) — Official Inflation (IPC) & GDP Growth (PIB)
6. TradingView Global Spot (scanner.tradingview.com/global/scan) — Live Gold/Silver (converted to TND/g 24K/22K/21K/18K),
   Brent & WTI crude oil, and real-time TND forex crosses
"""

from __future__ import annotations

import html as html_lib
import json
import logging
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("twensa-finance")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
}

TUNIS_TZ = timezone(timedelta(hours=1))
TROY_OZ_GRAMS = 31.1034768

MAJOR_CURRENCIES = ["EUR", "USD", "GBP", "CHF", "CAD", "SAR", "AED", "QAR", "KWD", "JPY", "CNY", "LYD"]

MONTHS_FR = {
    "janvier": "01", "février": "02", "fevrier": "02", "mars": "03",
    "avril": "04", "mai": "05", "juin": "06", "juillet": "07",
    "août": "08", "aout": "08", "septembre": "09", "octobre": "10",
    "novembre": "11", "décembre": "12", "decembre": "12",
}

MONTH_SHORT_EN = {
    "01": "Jan", "02": "Feb", "03": "Mar", "04": "Apr",
    "05": "May", "06": "Jun", "07": "Jul", "08": "Aug",
    "09": "Sep", "10": "Oct", "11": "Nov", "12": "Dec",
}

BANK_IMAGE_HINTS = {
    "bna", "stb", "biat", "attijari", "bh", "amen", "uib", "zitouna",
    "ubci", "atb", "bt", "baraka", "wifak", "poste", "qnb", "tsb",
    "bte", "btl", "btk", "abc", "citibank", "bft", "stusid", "tqb",
}


def make_session() -> requests.Session:
    s = requests.Session()
    s.headers.update(HEADERS)
    retry = Retry(
        total=3,
        connect=3,
        read=3,
        backoff_factor=0.6,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET", "POST"),
    )
    adapter = HTTPAdapter(max_retries=retry)
    s.mount("https://", adapter)
    s.mount("http://", adapter)
    return s


def clean_html(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text or "")
    text = html_lib.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def parse_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip()
    if not s or s in ("-", "--", "N/A", "null", "None"):
        return None
    s = s.replace("\xa0", "").replace(" ", "").replace("%", "")
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def round_opt(val: Optional[float], digits: int = 2) -> Optional[float]:
    if val is None:
        return None
    return round(val, digits)


def get_market_status(now_tunis: datetime, last_session: str) -> Dict[str, Any]:
    wd = now_tunis.weekday()
    hhmm = now_tunis.hour * 100 + now_tunis.minute
    is_open = (wd < 5) and (900 <= hhmm <= 1430)
    if wd < 5 and 830 <= hhmm < 900:
        state = "pre_open"
    elif is_open:
        state = "open"
    else:
        state = "closed"
    return {
        "is_open": is_open,
        "state": state,
        "session_hours": "09:00 - 14:30 (Tunis)",
        "last_session": last_session,
    }


def fetch_tunisievaleurs_indices(session: requests.Session) -> Dict[str, Any]:
    url = "https://data.tunisievaleurs.com/ww2_marche.aspx"
    r = session.get(url, timeout=15)
    r.raise_for_status()
    root = ET.fromstring(r.content)
    idx = root.find("indices")
    if idx is None:
        raise ValueError("Missing <indices> node in Tunisie Valeurs XML")

    def txt(tag: str) -> str:
        el = idx.find(tag)
        return el.text.strip() if el is not None and el.text else ""

    px1_val = parse_float(txt("px1val"))
    px1_clot = parse_float(txt("px1clot"))
    px1_var_pct = parse_float(txt("px1varpr")) or parse_float(txt("px1var"))
    px1_change = round(px1_val - px1_clot, 2) if (px1_val is not None and px1_clot is not None) else None

    px20_val = parse_float(txt("px20val"))
    px20_clot = parse_float(txt("px20clot"))
    px20_var = parse_float(txt("px20var"))
    px20_var_pct = parse_float(txt("px20varpr"))
    if px20_var is None and px20_val is not None and px20_clot is not None:
        px20_var = round(px20_val - px20_clot, 2)

    vol = parse_float(txt("volume"))
    updated = txt("derndatetime")

    return {
        "tunindex": {
            "name": "TUNINDEX",
            "value": round_opt(px1_val, 2),
            "prev_close": round_opt(px1_clot, 2),
            "change": round_opt(px1_change, 2),
            "change_pct": round_opt(px1_var_pct, 2),
            "ytd_pct": round_opt(parse_float(txt("ytd")), 2),
            "yoy_pct": round_opt(parse_float(txt("yoy")), 2),
            "updated": updated,
        },
        "tunindex20": {
            "name": "TUNINDEX 20",
            "value": round_opt(px20_val, 2),
            "prev_close": round_opt(px20_clot, 2),
            "change": round_opt(px20_var, 2),
            "change_pct": round_opt(px20_var_pct, 2),
            "updated": updated,
        },
        "session_volume_tnd": round_opt(vol, 0),
        "last_session": updated,
    }


def fetch_tunisievaleurs_sicav(session: requests.Session) -> List[Dict[str, Any]]:
    url = "https://data.tunisievaleurs.com/ww2_vl.aspx"
    r = session.get(url, timeout=15)
    r.raise_for_status()
    root = ET.fromstring(r.content)
    funds: List[Dict[str, Any]] = []
    type_labels = {"o": "Obligataire", "m": "Mixte", "a": "Actions", "d": "Dédié / CEA"}

    for opc in root.findall("OPC"):
        name = (opc.findtext("Lib") or "").strip()
        date_str = (opc.findtext("Date") or "").strip()
        vl = parse_float(opc.findtext("VL"))
        vlv = parse_float(opc.findtext("VLv"))
        ftype = (opc.findtext("TYPE") or "").strip().lower()
        if not name or vl is None:
            continue
        chg_pct = None
        if vlv and vlv > 0:
            chg_pct = round(((vl - vlv) / vlv) * 100.0, 3)
        funds.append({
            "name": name,
            "date": date_str,
            "vl": round(vl, 3),
            "prev_vl": round_opt(vlv, 3),
            "change_pct": chg_pct,
            "category": type_labels.get(ftype, "OPCVM"),
        })
    return funds


def fetch_tunisia_equities(session: requests.Session) -> Dict[str, Any]:
    url = "https://scanner.tradingview.com/tunisia/scan"
    cols = [
        "name", "description", "logoid", "close", "change", "change_abs",
        "open", "high", "low", "volume", "Value.Traded",
        "market_cap_basic", "sector", "industry",
        "price_earnings_ttm", "dividend_yield_recent",
        "Perf.W", "Perf.1M", "Perf.3M", "Perf.YTD", "Perf.Y",
        "price_52_week_high", "price_52_week_low", "currency",
    ]
    payload = {
        "columns": cols,
        "range": [0, 150],
        "sort": {"sortBy": "market_cap_basic", "sortOrder": "desc"},
    }
    r = session.post(url, json=payload, timeout=15)
    r.raise_for_status()
    raw = r.json().get("data", [])

    stocks: List[Dict[str, Any]] = []
    sectors_acc: Dict[str, Dict[str, Any]] = {}
    advancers = decliners = unchanged = 0
    total_cap = 0.0
    total_turnover = 0.0

    for item in raw:
        d = item.get("d", [])
        if len(d) < len(cols):
            continue
        row = dict(zip(cols, d))
        ticker = str(row["name"] or "").strip()
        price = parse_float(row["close"])
        if not ticker or price is None:
            continue

        chg_pct = round_opt(parse_float(row["change"]), 2)
        chg_abs = round_opt(parse_float(row["change_abs"]), 3)
        vol = parse_float(row["volume"]) or 0.0
        turnover = parse_float(row["Value.Traded"]) or (vol * price)
        mcap = parse_float(row["market_cap_basic"]) or 0.0
        sector = str(row["sector"] or "Other").strip() or "Other"
        industry = str(row["industry"] or "").strip()

        if chg_pct is not None:
            if chg_pct > 0.001:
                advancers += 1
            elif chg_pct < -0.001:
                decliners += 1
            else:
                unchanged += 1
        else:
            unchanged += 1

        total_cap += mcap
        total_turnover += turnover

        logoid = str(row.get("logoid") or "").strip()
        logo_url = f"https://s3-symbol-logo.tradingview.com/{logoid}.svg" if logoid else ""

        stock_obj = {
            "ticker": ticker,
            "name": str(row["description"] or ticker).strip(),
            "logo": logo_url,
            "sector": sector,
            "industry": industry,
            "price": round(price, 3),
            "change_pct": chg_pct if chg_pct is not None else 0.0,
            "change_abs": chg_abs if chg_abs is not None else 0.0,
            "open": round_opt(parse_float(row["open"]), 3),
            "high": round_opt(parse_float(row["high"]), 3),
            "low": round_opt(parse_float(row["low"]), 3),
            "volume": int(round(vol)),
            "turnover": round(turnover, 2),
            "market_cap": round(mcap, 0) if mcap > 0 else None,
            "pe": round_opt(parse_float(row["price_earnings_ttm"]), 2),
            "div_yield": round_opt(parse_float(row["dividend_yield_recent"]), 2),
            "perf_w": round_opt(parse_float(row["Perf.W"]), 2),
            "perf_1m": round_opt(parse_float(row["Perf.1M"]), 2),
            "perf_3m": round_opt(parse_float(row["Perf.3M"]), 2),
            "perf_ytd": round_opt(parse_float(row["Perf.YTD"]), 2),
            "perf_1y": round_opt(parse_float(row["Perf.Y"]), 2),
            "high_52w": round_opt(parse_float(row["price_52_week_high"]), 3),
            "low_52w": round_opt(parse_float(row["price_52_week_low"]), 3),
        }
        stocks.append(stock_obj)

        sec = sectors_acc.setdefault(sector, {
            "name": sector,
            "count": 0,
            "weighted_chg": 0.0,
            "weight_sum": 0.0,
            "simple_chg_sum": 0.0,
            "total_cap": 0.0,
            "total_turnover": 0.0,
            "advancers": 0,
            "decliners": 0,
            "leader": None,
        })
        sec["count"] += 1
        sec["total_cap"] += mcap
        sec["total_turnover"] += turnover
        c = stock_obj["change_pct"]
        sec["simple_chg_sum"] += c
        if mcap > 0:
            sec["weighted_chg"] += c * mcap
            sec["weight_sum"] += mcap
        if c > 0.001:
            sec["advancers"] += 1
        elif c < -0.001:
            sec["decliners"] += 1
        if sec["leader"] is None or (mcap > (sec["leader"]["market_cap"] or 0)):
            sec["leader"] = {"ticker": ticker, "name": stock_obj["name"], "market_cap": mcap}

    sectors: List[Dict[str, Any]] = []
    for sec in sectors_acc.values():
        avg_chg = (
            sec["weighted_chg"] / sec["weight_sum"]
            if sec["weight_sum"] > 0
            else (sec["simple_chg_sum"] / max(1, sec["count"]))
        )
        sectors.append({
            "name": sec["name"],
            "count": sec["count"],
            "change_pct": round(avg_chg, 2),
            "total_cap": round(sec["total_cap"], 0),
            "total_turnover": round(sec["total_turnover"], 2),
            "advancers": sec["advancers"],
            "decliners": sec["decliners"],
            "leader": sec["leader"]["ticker"] if sec["leader"] else "",
        })
    sectors.sort(key=lambda x: x["total_cap"], reverse=True)

    gainers = sorted([x for x in stocks if x["change_pct"] > 0], key=lambda x: x["change_pct"], reverse=True)[:10]
    losers = sorted([x for x in stocks if x["change_pct"] < 0], key=lambda x: x["change_pct"])[:10]
    most_active = sorted(stocks, key=lambda x: x["turnover"], reverse=True)[:10]

    return {
        "stocks": stocks,
        "sectors": sectors,
        "total_market_cap_tnd": round(total_cap, 0),
        "total_turnover_tnd": round(total_turnover, 2),
        "breadth": {
            "advancers": advancers,
            "decliners": decliners,
            "unchanged": unchanged,
            "total": len(stocks),
        },
        "movers": {
            "gainers": [{"ticker": x["ticker"], "name": x["name"], "logo": x["logo"], "price": x["price"], "change_pct": x["change_pct"], "volume": x["volume"], "turnover": x["turnover"]} for x in gainers],
            "losers": [{"ticker": x["ticker"], "name": x["name"], "logo": x["logo"], "price": x["price"], "change_pct": x["change_pct"], "volume": x["volume"], "turnover": x["turnover"]} for x in losers],
            "most_active": [{"ticker": x["ticker"], "name": x["name"], "logo": x["logo"], "price": x["price"], "change_pct": x["change_pct"], "volume": x["volume"], "turnover": x["turnover"]} for x in most_active],
        },
    }


def fetch_bct_exchange(session: requests.Session) -> Dict[str, Any]:
    url = "https://www.bct.gov.tn/bct/siteprod/cours.jsp"
    r = session.get(url, timeout=20)
    r.raise_for_status()
    r.encoding = r.apparent_encoding or "utf-8"

    date_m = re.search(r"(\d{2}/\d{2}/\d{4})", r.text)
    bct_date = date_m.group(1) if date_m else ""

    tables = re.findall(r"<table[^>]*>(.*?)</table>", r.text, re.S | re.I)
    interbank: List[Dict[str, Any]] = []
    cash_rates: Dict[str, float] = {}
    forward: List[Dict[str, Any]] = []

    def parse_rate_table(tbl_html: str) -> List[Dict[str, Any]]:
        out = []
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", tbl_html, re.S | re.I):
            cells = [clean_html(c) for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", tr, re.S | re.I)]
            if len(cells) >= 4:
                code = cells[1].strip().upper()
                unit = parse_float(cells[2])
                val = parse_float(cells[3])
                if re.fullmatch(r"[A-Z]{3}", code) and unit and val:
                    out.append({
                        "code": code,
                        "name": cells[0].strip().title(),
                        "unit": int(unit),
                        "rate": round(val, 4),
                        "unit_rate": round(val / unit, 5),
                    })
        return out

    if len(tables) >= 1:
        interbank = parse_rate_table(tables[0])
    if len(tables) >= 2:
        for item in parse_rate_table(tables[1]):
            cash_rates[item["code"]] = item["rate"]
    if len(tables) >= 3:
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", tables[2], re.S | re.I):
            cells = [clean_html(c) for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", tr, re.S | re.I)]
            if len(cells) >= 3 and "mois" in cells[0].lower():
                usd_v = parse_float(cells[1])
                eur_v = parse_float(cells[2])
                if usd_v and eur_v:
                    forward.append({
                        "period": cells[0],
                        "usd": round(usd_v, 4),
                        "eur": round(eur_v, 4),
                    })

    for item in interbank:
        if item["code"] in cash_rates:
            item["bct_note_rate"] = cash_rates[item["code"]]

    priority = {c: i for i, c in enumerate(MAJOR_CURRENCIES)}
    interbank.sort(key=lambda x: (priority.get(x["code"], 99), x["code"]))

    return {
        "bct_date": bct_date,
        "bct_interbank": interbank,
        "bct_forward": forward,
    }


def fetch_bct_macro(session: requests.Session) -> Dict[str, Any]:
    url = "https://www.bct.gov.tn/bct/siteprod/indicateurs.jsp"
    r = session.get(url, timeout=20)
    r.raise_for_status()
    r.encoding = r.apparent_encoding or "utf-8"

    year_now = datetime.now(TUNIS_TZ).year
    tables = re.findall(r"<table[^>]*>(.*?)</table>", r.text, re.S | re.I)
    macro: Dict[str, Any] = {}

    if tables:
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", tables[0], re.S | re.I)
        parsed_rows = [
            [clean_html(c) for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", tr, re.S | re.I)]
            for tr in rows
        ]

        def extract_row(cells: List[str]) -> Optional[Dict[str, Any]]:
            if len(cells) < 7:
                return None
            dt = cells[2]
            val = parse_float(cells[3])
            if val is None:
                return None
            return {
                "date": f"{dt}/{year_now}" if re.fullmatch(r"\d{2}/\d{2}", dt) else dt,
                "value": round(val, 4),
                "prev_day": round_opt(parse_float(cells[4]), 4),
                "prev_year": round_opt(parse_float(cells[5]), 4),
                "diff_yoy": round_opt(parse_float(cells[6]), 4),
                "diff_dod": round_opt(parse_float(cells[7]), 4) if len(cells) > 7 else None,
            }

        section = ""
        for idx, cells in enumerate(parsed_rows):
            if len(cells) >= 2 and cells[0] == "1":
                section = cells[1].lower()
                if idx + 1 < len(parsed_rows):
                    nxt = parsed_rows[idx + 1]
                    if len(nxt) >= 7 and nxt[1] == "":
                        data = extract_row(nxt)
                        if data:
                            if "billets et monnaies" in section:
                                macro["currency_circulation_md"] = data
                            elif "recettes touristiques" in section:
                                macro["tourism_receipts_md"] = data
                            elif "revenus du travail" in section:
                                macro["remittances_md"] = data
                            elif "service de la dette" in section:
                                macro["external_debt_service_md"] = data
                continue

            if len(cells) >= 7 and cells[1]:
                lbl = cells[1].lower()
                data = extract_row(cells)
                if not data:
                    continue
                if "directeur" in lbl and "taux" in lbl:
                    macro["policy_rate"] = data
                elif "(tm)" in lbl or ("taux" in lbl and "mon" in lbl):
                    macro["tm_daily"] = data
                elif "refinancement" in lbl and "global" in lbl:
                    macro["refinancing_md"] = data
                elif "court terme" in lbl and "bons" in lbl:
                    macro["treasury_btc_md"] = data
                elif "assimilables" in lbl and "bons" in lbl:
                    macro["treasury_bta_md"] = data
                elif "en valeur" in lbl and "devises" in section:
                    macro["reserves_md"] = data
                elif "importation" in lbl and "jours" in lbl:
                    data["value"] = int(round(data["value"]))
                    if data["prev_year"] is not None:
                        data["prev_year"] = int(round(data["prev_year"]))
                    if data["diff_yoy"] is not None:
                        data["diff_yoy"] = int(round(data["diff_yoy"]))
                    macro["reserves_days"] = data

    tmm_url = "https://www.bct.gov.tn/bct/siteprod/tableau_statistique_a.jsp?params=PL203105"
    try:
        rt = session.get(tmm_url, timeout=20)
        rt.raise_for_status()
        rt.encoding = rt.apparent_encoding or "utf-8"
        t_tables = re.findall(r"<table[^>]*>(.*?)</table>", rt.text, re.S | re.I)
        tmm_series: List[Dict[str, Any]] = []
        for tbl in t_tables:
            trows = re.findall(r"<tr[^>]*>(.*?)</tr>", tbl, re.S | re.I)
            if len(trows) < 12:
                continue
            header = [clean_html(c) for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", trows[0], re.S | re.I)]
            years = [h for h in header[1:] if re.fullmatch(r"20\d{2}", h)]
            if not years:
                continue
            by_year_month: Dict[str, float] = {}
            for tr in trows[1:]:
                cells = [clean_html(c) for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", tr, re.S | re.I)]
                if len(cells) < 2:
                    continue
                m_key = cells[0].lower().strip()
                m_num = MONTHS_FR.get(m_key)
                if not m_num:
                    continue
                for yi, yr in enumerate(years):
                    if yi + 1 < len(cells):
                        v = parse_float(cells[yi + 1])
                        if v is not None:
                            by_year_month[f"{yr}-{m_num}"] = round(v, 3)
            for period in sorted(by_year_month.keys()):
                yr, mn = period.split("-")
                tmm_series.append({
                    "period": period,
                    "label": f"{MONTH_SHORT_EN[mn]} {yr[2:]}",
                    "value": by_year_month[period],
                })
            if tmm_series:
                break

        if tmm_series:
            macro["tmm_history"] = tmm_series[-36:]
            latest = tmm_series[-1]
            macro["tmm_latest"] = {
                "period": latest["period"],
                "label": latest["label"],
                "value": latest["value"],
                "prev_value": tmm_series[-2]["value"] if len(tmm_series) >= 2 else None,
            }
    except Exception as e:
        log.warning("BCT TMM history fetch failed: %s", e)

    return macro


def fetch_ins_macro(session: requests.Session) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    try:
        r = session.get("https://www.ins.tn/", timeout=15)
        r.raise_for_status()
        txt = clean_html(r.text)

        m_inf = re.search(
            r"Indice des prix à la consommation[,\s]+([A-Za-zéèêûôîàç]+\s+20\d{2}).*?inflation[^0-9]{0,60}(\d+[,\.]\d+)\s*%",
            txt, re.I
        )
        if not m_inf:
            m_inf = re.search(r"taux d[’']inflation[^0-9]{0,50}(\d+[,\.]\d+)\s*%", txt, re.I)
            if m_inf:
                out["inflation_cpi"] = {"value": parse_float(m_inf.group(1)), "period": "", "source": "INS"}
        else:
            out["inflation_cpi"] = {
                "value": parse_float(m_inf.group(2)),
                "period": m_inf.group(1).strip(),
                "source": "INS",
            }

        m_gdp = re.search(
            r"PIB.*?croissance[^0-9]{0,40}(-?\d+[,\.]\d+)\s*%[^.]{0,80}(premier|deuxième|troisième|quatrième)\s+trimestre\s+(?:de\s+l[’']année\s+)?(20\d{2})",
            txt, re.I
        )
        if m_gdp:
            q_map = {"premier": "T1", "deuxième": "T2", "troisième": "T3", "quatrième": "T4"}
            q_lbl = f"{q_map.get(m_gdp.group(2).lower(), 'T?')} {m_gdp.group(3)}"
            out["gdp_growth"] = {
                "value": parse_float(m_gdp.group(1)),
                "period": q_lbl,
                "source": "INS",
            }
    except Exception as e:
        log.warning("INS macro fetch failed: %s", e)
    return out


def classify_institution(img_file: str, name: str) -> str:
    img_low = img_file.lower()
    name_low = name.lower()
    if img_low.startswith("bc"):
        return "bureau"
    stem = img_low.rsplit(".", 1)[0]
    if stem in BANK_IMAGE_HINTS or any(
        k in name_low for k in ("banque", "bank", "poste", "biat", "bna", "stb", "ubci", "uib", "atb", "bh ", "baraka", "wifak", "qnb", "tsb", "btk", "bte", "btl")
    ):
        return "bank"
    return "bureau"


def parse_floussify_section(html_chunk: str) -> List[Dict[str, Any]]:
    end = html_chunk.find("</tbody>")
    if end != -1:
        html_chunk = html_chunk[:end]
    pattern = re.compile(
        r'<img[^>]+src="/images/([^"]+)"[^>]*>.*?'
        r'<span class="fw-bold"[^>]*>([^<]+)</span>.*?'
        r'<small>([^<]+)</small>.*?</table>\s*</td>\s*'
        r'<td[^>]*>([^<]*)</td>\s*'
        r'<td[^>]*>([0-9.,]+)</td>',
        re.S,
    )
    rows: List[Dict[str, Any]] = []
    seen = set()
    for img, name, dt, unit_s, rate_s in pattern.findall(html_chunk):
        name_c = html_lib.unescape(name).strip()
        rate = parse_float(rate_s)
        unit = int(parse_float(unit_s) or 1)
        if not name_c or rate is None or name_c in seen:
            continue
        seen.add(name_c)
        rows.append({
            "name": name_c,
            "type": classify_institution(img, name_c),
            "logo": f"https://www.floussify.com/images/{img.strip()}" if img.strip() else "",
            "unit": unit,
            "rate": round(rate, 4),
            "updated": dt.strip(),
        })
    return rows


def fetch_floussify_comparator(
    session: requests.Session,
    bct_interbank: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    currencies = ["EUR", "USD", "GBP", "CHF", "CAD", "SAR", "AED", "QAR", "KWD", "JPY", "CNY", "LYD"]
    bct_ref = {x["code"]: x["unit_rate"] for x in (bct_interbank or []) if x.get("unit_rate")}
    comparators: Dict[str, Any] = {}

    def is_sane_rate(code: str, unit: int, rate: Optional[float]) -> bool:
        if rate is None or rate <= 0:
            return False
        ref_unit = bct_ref.get(code)
        if not ref_unit:
            return True
        expected = ref_unit * max(1, unit)
        return (expected * 0.75) <= rate <= (expected * 1.25)

    for code in currencies:
        url = f"https://www.floussify.com/devise/{code.lower()}/"
        try:
            r = session.get(url, timeout=14, headers={"Connection": "close"})
            if r.status_code != 200:
                continue
            time.sleep(0.25)

            m_achat = re.search(r'id="tableAchat"(.*?)id="tableVente"', r.text, re.S)
            m_vente = re.search(r'id="tableVente"(.*?)</tbody>', r.text, re.S)

            buy_rows = parse_floussify_section(m_achat.group(1)) if m_achat else []
            sell_rows = parse_floussify_section(m_vente.group(1) + "</tbody>") if m_vente else []

            merged: Dict[str, Dict[str, Any]] = {}
            unit_val = 1
            for row in buy_rows:
                unit_val = row["unit"]
                if not is_sane_rate(code, row["unit"], row["rate"]):
                    continue
                merged[row["name"]] = {
                    "name": row["name"],
                    "type": row["type"],
                    "logo": row.get("logo", ""),
                    "unit": row["unit"],
                    "buy": row["rate"],
                    "sell": None,
                    "updated": row["updated"],
                }
            for row in sell_rows:
                unit_val = row["unit"]
                if not is_sane_rate(code, row["unit"], row["rate"]):
                    continue
                if row["name"] in merged:
                    merged[row["name"]]["sell"] = row["rate"]
                    if not merged[row["name"]].get("logo") and row.get("logo"):
                        merged[row["name"]]["logo"] = row["logo"]
                else:
                    merged[row["name"]] = {
                        "name": row["name"],
                        "type": row["type"],
                        "logo": row.get("logo", ""),
                        "unit": row["unit"],
                        "buy": None,
                        "sell": row["rate"],
                        "updated": row["updated"],
                    }

            inst_list = []
            for item in merged.values():
                if item["buy"] is not None and item["sell"] is not None:
                    if item["sell"] < item["buy"] * 0.99:
                        item["sell"] = None
                        item["spread"] = None
                        item["spread_pct"] = None
                    else:
                        item["spread"] = round(item["sell"] - item["buy"], 4)
                        item["spread_pct"] = round(((item["sell"] - item["buy"]) / item["buy"]) * 100.0, 2) if item["buy"] else None
                else:
                    item["spread"] = None
                    item["spread_pct"] = None
                if item["buy"] is not None or item["sell"] is not None:
                    inst_list.append(item)

            if not inst_list:
                continue

            with_buy = [x for x in inst_list if x["buy"] is not None]
            with_sell = [x for x in inst_list if x["sell"] is not None]
            banks_buy = [x for x in with_buy if x["type"] == "bank"]
            banks_sell = [x for x in with_sell if x["type"] == "bank"]

            best_buy = max(with_buy, key=lambda x: x["buy"]) if with_buy else None
            best_sell = min(with_sell, key=lambda x: x["sell"]) if with_sell else None
            best_bank_buy = max(banks_buy, key=lambda x: x["buy"]) if banks_buy else None
            best_bank_sell = min(banks_sell, key=lambda x: x["sell"]) if banks_sell else None

            inst_list.sort(key=lambda x: (0 if x["type"] == "bank" else 1, -(x["buy"] or 0)))

            comparators[code] = {
                "currency": code,
                "unit": unit_val,
                "best_buy": {"name": best_buy["name"], "rate": best_buy["buy"], "type": best_buy["type"], "updated": best_buy["updated"]} if best_buy else None,
                "best_sell": {"name": best_sell["name"], "rate": best_sell["sell"], "type": best_sell["type"], "updated": best_sell["updated"]} if best_sell else None,
                "best_bank_buy": {"name": best_bank_buy["name"], "rate": best_bank_buy["buy"], "updated": best_bank_buy["updated"]} if best_bank_buy else None,
                "best_bank_sell": {"name": best_bank_sell["name"], "rate": best_bank_sell["sell"], "updated": best_bank_sell["updated"]} if best_bank_sell else None,
                "institutions": inst_list,
            }
            log.info("Floussify %s: %d institutions (%d banks)", code, len(inst_list), sum(1 for x in inst_list if x["type"] == "bank"))
        except Exception as e:
            log.warning("Floussify %s failed: %s", code, e)

    return comparators


def fetch_global_commodities_and_fx(session: requests.Session, usd_tnd_fallback: float = 3.10) -> Dict[str, Any]:
    url = "https://scanner.tradingview.com/global/scan"
    tickers = [
        "TVC:GOLD", "TVC:SILVER", "TVC:UKOIL", "TVC:USOIL",
        "FX_IDC:EURTND", "FX_IDC:USDTND", "FX_IDC:GBPTND",
        "FX_IDC:CHFTND", "FX_IDC:CADTND", "FX_IDC:EURUSD",
    ]
    cols = ["name", "description", "close", "change", "change_abs", "open", "high", "low", "Perf.1M", "Perf.YTD"]
    r = session.post(url, json={"symbols": {"tickers": tickers}, "columns": cols}, timeout=15)
    r.raise_for_status()

    by_sym: Dict[str, Dict[str, Any]] = {}
    for item in r.json().get("data", []):
        sym = item.get("s", "")
        d = item.get("d", [])
        if len(d) >= len(cols):
            by_sym[sym] = dict(zip(cols, d))

    usd_tnd = parse_float(by_sym.get("FX_IDC:USDTND", {}).get("close")) or usd_tnd_fallback
    gold_oz = parse_float(by_sym.get("TVC:GOLD", {}).get("close"))
    silver_oz = parse_float(by_sym.get("TVC:SILVER", {}).get("close"))
    brent = parse_float(by_sym.get("TVC:UKOIL", {}).get("close"))
    wti = parse_float(by_sym.get("TVC:USOIL", {}).get("close"))

    gold_24k_g_tnd = (gold_oz / TROY_OZ_GRAMS) * usd_tnd if gold_oz else None
    silver_g_tnd = (silver_oz / TROY_OZ_GRAMS) * usd_tnd if silver_oz else None

    commodities = {
        "gold_oz_usd": round_opt(gold_oz, 2),
        "gold_change_pct": round_opt(parse_float(by_sym.get("TVC:GOLD", {}).get("change")), 2),
        "gold_ytd_pct": round_opt(parse_float(by_sym.get("TVC:GOLD", {}).get("Perf.YTD")), 2),
        "gold_tnd_gram": {
            "k24": round_opt(gold_24k_g_tnd, 2),
            "k22": round_opt(gold_24k_g_tnd * (22.0 / 24.0), 2) if gold_24k_g_tnd else None,
            "k21": round_opt(gold_24k_g_tnd * (21.0 / 24.0), 2) if gold_24k_g_tnd else None,
            "k18": round_opt(gold_24k_g_tnd * (18.0 / 24.0), 2) if gold_24k_g_tnd else None,
        },
        "silver_oz_usd": round_opt(silver_oz, 3),
        "silver_change_pct": round_opt(parse_float(by_sym.get("TVC:SILVER", {}).get("change")), 2),
        "silver_tnd_gram": round_opt(silver_g_tnd, 2),
        "brent_usd": round_opt(brent, 2),
        "brent_change_pct": round_opt(parse_float(by_sym.get("TVC:UKOIL", {}).get("change")), 2),
        "wti_usd": round_opt(wti, 2),
        "wti_change_pct": round_opt(parse_float(by_sym.get("TVC:USOIL", {}).get("change")), 2),
        "usd_tnd_ref": round(usd_tnd, 4),
    }

    live_crosses: Dict[str, Any] = {}
    for code, sym in [
        ("EUR", "FX_IDC:EURTND"),
        ("USD", "FX_IDC:USDTND"),
        ("GBP", "FX_IDC:GBPTND"),
        ("CHF", "FX_IDC:CHFTND"),
        ("CAD", "FX_IDC:CADTND"),
        ("EURUSD", "FX_IDC:EURUSD"),
    ]:
        row = by_sym.get(sym)
        if row and row.get("close") is not None:
            live_crosses[code] = {
                "rate": round(float(row["close"]), 4),
                "change_pct": round_opt(parse_float(row.get("change")), 2),
                "change_abs": round_opt(parse_float(row.get("change_abs")), 4),
                "high": round_opt(parse_float(row.get("high")), 4),
                "low": round_opt(parse_float(row.get("low")), 4),
            }

    return {"commodities": commodities, "live_crosses": live_crosses}


def load_previous(path: Path) -> Dict[str, Any]:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def main() -> int:
    out_path = Path(os.environ.get("FINANCE_OUTPUT_PATH", Path(__file__).resolve().parent / "data" / "finance.json"))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    prev = load_previous(out_path)

    session = make_session()
    now_utc = datetime.now(timezone.utc)
    now_tunis = now_utc.astimezone(TUNIS_TZ)
    errors: List[str] = []

    try:
        tv_indices = fetch_tunisievaleurs_indices(session)
        log.info("Tunisie Valeurs TUNINDEX=%.2f (%+.2f%%) | Vol=%s",
                 tv_indices["tunindex"]["value"] or 0,
                 tv_indices["tunindex"]["change_pct"] or 0,
                 tv_indices["session_volume_tnd"])
    except Exception as e:
        log.error("Tunisie Valeurs indices failed: %s", e)
        errors.append(f"indices: {e}")
        tv_indices = prev.get("indices", {})

    try:
        eq = fetch_tunisia_equities(session)
        log.info("TradingView Tunisia equities: %d stocks, %d sectors", len(eq["stocks"]), len(eq["sectors"]))
    except Exception as e:
        log.error("TradingView Tunisia equities failed: %s", e)
        errors.append(f"equities: {e}")
        eq = {
            "stocks": prev.get("stocks", []),
            "sectors": prev.get("sectors", []),
            "total_market_cap_tnd": prev.get("indices", {}).get("total_market_cap_tnd"),
            "total_turnover_tnd": prev.get("indices", {}).get("total_turnover_tnd"),
            "breadth": prev.get("indices", {}).get("breadth", {}),
            "movers": prev.get("movers", {}),
        }

    try:
        sicav = fetch_tunisievaleurs_sicav(session)
        log.info("Tunisie Valeurs SICAV/OPCVM: %d funds", len(sicav))
    except Exception as e:
        log.warning("SICAV fetch failed: %s", e)
        errors.append(f"sicav: {e}")
        sicav = prev.get("sicav", [])

    try:
        bct_fx = fetch_bct_exchange(session)
        log.info("BCT Interbank FX (%s): %d currencies", bct_fx["bct_date"], len(bct_fx["bct_interbank"]))
    except Exception as e:
        log.error("BCT exchange failed: %s", e)
        errors.append(f"bct_fx: {e}")
        bct_fx = {
            "bct_date": prev.get("exchange", {}).get("bct_date", ""),
            "bct_interbank": prev.get("exchange", {}).get("bct_interbank", []),
            "bct_forward": prev.get("exchange", {}).get("bct_forward", []),
        }

    try:
        macro = fetch_bct_macro(session)
        ins_data = fetch_ins_macro(session)
        macro.update(ins_data)
        log.info("BCT Macro: Policy=%.2f%%, Reserves=%s days, TMM history=%d pts",
                 (macro.get("policy_rate") or {}).get("value") or 0,
                 (macro.get("reserves_days") or {}).get("value"),
                 len(macro.get("tmm_history", [])))
    except Exception as e:
        log.error("BCT/INS macro failed: %s", e)
        errors.append(f"macro: {e}")
        macro = prev.get("macro", {})

    try:
        comparators = fetch_floussify_comparator(session, bct_fx.get("bct_interbank", []))
        if not comparators:
            comparators = prev.get("exchange", {}).get("comparators", {})
    except Exception as e:
        log.error("Floussify comparator failed: %s", e)
        errors.append(f"floussify: {e}")
        comparators = prev.get("exchange", {}).get("comparators", {})

    bct_usd = next((x["unit_rate"] for x in bct_fx.get("bct_interbank", []) if x["code"] == "USD"), 3.10)
    try:
        glob = fetch_global_commodities_and_fx(session, usd_tnd_fallback=bct_usd)
        commodities = glob["commodities"]
        live_crosses = glob["live_crosses"]
        log.info("Commodities: Gold=$%.2f (24K=%.2f TND/g), Brent=$%.2f",
                 commodities.get("gold_oz_usd") or 0,
                 (commodities.get("gold_tnd_gram") or {}).get("k24") or 0,
                 commodities.get("brent_usd") or 0)
    except Exception as e:
        log.error("Global commodities/FX failed: %s", e)
        errors.append(f"commodities: {e}")
        commodities = prev.get("commodities", {})
        live_crosses = prev.get("exchange", {}).get("live_crosses", {})

    indices_block = {
        "tunindex": tv_indices.get("tunindex", {}),
        "tunindex20": tv_indices.get("tunindex20", {}),
        "session_volume_tnd": tv_indices.get("session_volume_tnd") or eq.get("total_turnover_tnd"),
        "total_market_cap_tnd": eq.get("total_market_cap_tnd"),
        "total_turnover_tnd": eq.get("total_turnover_tnd"),
        "breadth": eq.get("breadth", {}),
    }

    today_key = now_tunis.strftime("%Y-%m-%d")
    history: List[Dict[str, Any]] = [
        h for h in prev.get("history", []) if isinstance(h, dict) and h.get("date") != today_key
    ]
    eur_ref = (live_crosses.get("EUR") or {}).get("rate") or next(
        (x["unit_rate"] for x in bct_fx.get("bct_interbank", []) if x["code"] == "EUR"), None
    )
    usd_ref = (live_crosses.get("USD") or {}).get("rate") or bct_usd
    history.append({
        "date": today_key,
        "tunindex": (indices_block.get("tunindex") or {}).get("value"),
        "tunindex20": (indices_block.get("tunindex20") or {}).get("value"),
        "eur_tnd": round_opt(eur_ref, 4),
        "usd_tnd": round_opt(usd_ref, 4),
        "reserves_days": (macro.get("reserves_days") or {}).get("value"),
        "gold_24k_tnd": (commodities.get("gold_tnd_gram") or {}).get("k24"),
    })
    history = history[-365:]

    payload = {
        "schema_version": "1.0",
        "generated_at": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "tunis_time": now_tunis.strftime("%Y-%m-%d %H:%M:%S"),
        "market_status": get_market_status(now_tunis, tv_indices.get("last_session", "")),
        "sources": {
            "indices": "Tunisie Valeurs",
            "equities": "TradingView Institutional Tunisia Feed",
            "sicav": "Tunisie Valeurs OPCVM/SICAV",
            "bct": "Banque Centrale de Tunisie (BCT)",
            "banks_fx": "Floussify (Banques & Bureaux de Change)",
            "macro_ins": "Institut National de la Statistique (INS)",
            "commodities": "TradingView Global Spot",
        },
        "indices": indices_block,
        "stocks": eq.get("stocks", []),
        "sectors": eq.get("sectors", []),
        "movers": eq.get("movers", {}),
        "sicav": sicav,
        "exchange": {
            "bct_date": bct_fx.get("bct_date", ""),
            "bct_interbank": bct_fx.get("bct_interbank", []),
            "bct_forward": bct_fx.get("bct_forward", []),
            "live_crosses": live_crosses,
            "comparators": comparators,
        },
        "macro": macro,
        "commodities": commodities,
        "history": history,
        "diagnostics": {
            "stock_count": len(eq.get("stocks", [])),
            "bank_fx_currencies": len(comparators),
            "bct_currencies": len(bct_fx.get("bct_interbank", [])),
            "sicav_count": len(sicav),
            "errors": errors,
        },
    }

    tmp_path = out_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp_path.replace(out_path)
    size_kb = out_path.stat().st_size / 1024.0
    log.info("Wrote %s (%.1f KB) — errors=%d", out_path, size_kb, len(errors))
    return 0 if payload["diagnostics"]["stock_count"] > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
