# SPDX-License-Identifier: MIT
"""Core audit engine for ita-bhata-guard.

Offline mass-balance and hisab audit for a Bangladesh brick field
(ita bhata) from the munshi's CSV registers: moulding, kiln rounds,
sorting by grade, sales, and labour (sardar dadon) accounts.

Author: Abu Samet Ibna Haque
"""

from __future__ import annotations

import csv
import io
import statistics
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence

__version__ = "0.1.0"

BANGLA_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")

GRADE_ALIASES = {
    "1": "first",
    "1st": "first",
    "first": "first",
    "first class": "first",
    "prothom": "first",
    "2": "second",
    "2nd": "second",
    "second": "second",
    "second class": "second",
    "ditiyo": "second",
    "3": "third",
    "3rd": "third",
    "third": "third",
    "third class": "third",
    "tritiyo": "third",
    "half": "half",
    "adha": "half",
    "jhama": "jhama",
    "overburnt": "jhama",
    "over-burnt": "jhama",
    "over burnt": "jhama",
    "broken": "broken",
    "bhanga": "broken",
    "khowa": "broken",
}

KNOWN_GRADES = ["first", "second", "third", "half", "jhama", "broken"]
SALEABLE_GRADES = ["first", "second", "third", "half", "jhama"]


def parse_number(value: object) -> float:
    """Parse a number that may use Bangla digits, commas, or lakh words."""
    if value is None:
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().translate(BANGLA_DIGITS)
    if not text or text in {"-", "—"}:
        return 0.0
    multiplier = 1.0
    lowered = text.lower()
    for word, factor in (("crore", 10_000_000), ("lakh", 100_000), ("lac", 100_000),
                         ("hajar", 1_000), ("thousand", 1_000)):
        if lowered.endswith(word):
            multiplier = float(factor)
            text = text[: -len(word)].strip()
            break
    text = text.replace(",", "").replace("৳", "").replace("tk", "").strip()
    if not text:
        return 0.0
    return float(text) * multiplier


def indian_format(value: float) -> str:
    """Format with lakh/crore grouping, e.g. 1234567 -> 12,34,567."""
    negative = value < 0
    number = abs(value)
    if number == int(number):
        text = str(int(number))
        suffix = ""
    else:
        text = f"{number:,.2f}"
        whole, _, frac = text.partition(".")
        text = whole.replace(",", "")
        suffix = "." + frac
    if len(text) > 3:
        head, tail = text[:-3], text[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        text = ",".join(parts + [tail])
    return ("-" if negative else "") + text + suffix


def canonical_grade(value: object) -> str:
    text = str(value or "").strip().lower()
    return GRADE_ALIASES.get(text, text)


def parse_date(value: object) -> Optional[date]:
    text = str(value or "").strip().translate(BANGLA_DIGITS)
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def load_csv(path: str | Path, required: Sequence[str]) -> List[Dict[str, str]]:
    """Load a CSV, normalising headers to lower-case stripped names."""
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"{path}: empty CSV (no header row)")
        headers = [(name or "").strip().lower() for name in reader.fieldnames]
        missing = [col for col in required if col not in headers]
        if missing:
            raise ValueError(
                f"{path}: missing required column(s): {', '.join(missing)}; "
                f"found: {', '.join(headers)}"
            )
        rows: List[Dict[str, str]] = []
        for raw in reader:
            row = {}
            for original, normalised in zip(reader.fieldnames, headers):
                row[normalised] = (raw.get(original) or "").strip()
            if any(row.values()):
                rows.append(row)
        return rows


def _flag(flags: List[dict], code: str, severity: str, subject: str,
          detail_en: str, detail_bn: str, amount: float = 0.0) -> None:
    flags.append({
        "code": code,
        "severity": severity,
        "subject": subject,
        "detail_en": detail_en,
        "detail_bn": detail_bn,
        "amount": round(amount, 2),
    })


def audit(
    moulding: Sequence[dict] = (),
    kiln: Sequence[dict] = (),
    sorting: Sequence[dict] = (),
    sales: Sequence[dict] = (),
    labour: Sequence[dict] = (),
    *,
    today: Optional[date] = None,
    season_end: Optional[date] = None,
    coal_outlier_factor: float = 1.25,
    low_rate_factor: float = 0.8,
    round_max_days: int = 21,
    first_class_min_pct: Optional[float] = None,
) -> dict:
    """Run the full brick-field audit and return a JSON-ready report."""
    today = today or date.today()
    flags: List[dict] = []

    # ---- Moulding -------------------------------------------------------
    moulded_total = 0.0
    moulded_by_group: Dict[str, float] = defaultdict(float)
    moulding_by_day: Dict[date, float] = defaultdict(float)
    for row in moulding:
        qty = parse_number(row.get("moulded"))
        group = (row.get("group") or "unknown").strip()
        moulded_total += qty
        moulded_by_group[group] += qty
        day = parse_date(row.get("date"))
        if day:
            moulding_by_day[day] += qty
            if day > today:
                _flag(flags, "FUTURE_DATE", "warning", group,
                      f"Moulding row dated {day.isoformat()} is after today ({today.isoformat()}).",
                      f"{day.isoformat()} তারিখের ছাঁচের এন্ট্রি আজকের ({today.isoformat()}) পরের তারিখের।",
                      qty)

    # ---- Kiln rounds ----------------------------------------------------
    loaded_total = 0.0
    unloaded_total = 0.0
    coal_kg_total = 0.0
    coal_cost_total = 0.0
    rounds: List[dict] = []
    seen_round_ids = set()
    for row in kiln:
        round_id = (row.get("round_id") or "").strip() or "(unnamed)"
        loaded = parse_number(row.get("loaded"))
        unloaded = parse_number(row.get("unloaded"))
        coal_kg = parse_number(row.get("coal_kg"))
        coal_cost = parse_number(row.get("coal_cost"))
        loaded_date = parse_date(row.get("loaded_date"))
        unloaded_date = parse_date(row.get("unloaded_date"))
        loaded_total += loaded
        unloaded_total += unloaded
        coal_kg_total += coal_kg
        coal_cost_total += coal_cost
        if round_id in seen_round_ids:
            _flag(flags, "DUPLICATE_ROUND_ID", "warning", round_id,
                  f"Kiln round id '{round_id}' appears more than once; counts may be double-entered.",
                  f"ভাটার রাউন্ড আইডি '{round_id}' একাধিকবার এসেছে; হিসাব দ্বিগুণ হয়ে থাকতে পারে।")
        seen_round_ids.add(round_id)
        if unloaded > loaded:
            _flag(flags, "UNLOADED_MORE_THAN_LOADED", "critical", round_id,
                  f"Round {round_id}: unloaded {indian_format(unloaded)} > loaded "
                  f"{indian_format(loaded)} — impossible, check the register.",
                  f"রাউন্ড {round_id}: নামানো {indian_format(unloaded)} > তোলা "
                  f"{indian_format(loaded)} — অসম্ভব, খাতা যাচাই করুন।",
                  unloaded - loaded)
        kg_per_1000 = (coal_kg / loaded * 1000) if loaded and coal_kg else None
        days_in_kiln = None
        if loaded_date and not unloaded_date and unloaded == 0:
            days_in_kiln = (today - loaded_date).days
            if days_in_kiln > round_max_days:
                _flag(flags, "ROUND_STUCK", "warning", round_id,
                      f"Round {round_id} loaded {loaded_date.isoformat()} is still not unloaded "
                      f"after {days_in_kiln} days (limit {round_max_days}).",
                      f"রাউন্ড {round_id} {loaded_date.isoformat()} তারিখে তোলা, {days_in_kiln} দিনেও "
                      f"নামানো হয়নি (সীমা {round_max_days} দিন)।",
                      loaded)
        rounds.append({
            "round_id": round_id,
            "loaded": loaded,
            "unloaded": unloaded,
            "coal_kg": coal_kg,
            "coal_cost": coal_cost,
            "coal_kg_per_1000_loaded": round(kg_per_1000, 2) if kg_per_1000 else None,
            "loaded_date": loaded_date.isoformat() if loaded_date else None,
            "unloaded_date": unloaded_date.isoformat() if unloaded_date else None,
            "days_in_kiln": days_in_kiln,
        })

    coal_rates = [r["coal_kg_per_1000_loaded"] for r in rounds
                  if r["coal_kg_per_1000_loaded"]]
    coal_median = statistics.median(coal_rates) if coal_rates else None
    if coal_median:
        for r in rounds:
            rate = r["coal_kg_per_1000_loaded"]
            if rate and rate > coal_median * coal_outlier_factor:
                _flag(flags, "COAL_OUTLIER", "warning", r["round_id"],
                      f"Round {r['round_id']} burned {rate:.1f} kg coal per 1,000 loaded vs "
                      f"season median {coal_median:.1f} kg — check coal issue or firing.",
                      f"রাউন্ড {r['round_id']}-এ প্রতি ১,০০০ ইটে কয়লা লেগেছে {rate:.1f} কেজি, "
                      f"মৌসুমের মধ্যমা {coal_median:.1f} কেজি — কয়লা ইস্যু বা পোড়ানো যাচাই করুন।",
                      r["coal_kg"])

    # ---- Sorting --------------------------------------------------------
    sorted_by_grade: Dict[str, float] = defaultdict(float)
    for row in sorting:
        grade_raw = (row.get("grade") or "").strip()
        grade = canonical_grade(grade_raw)
        qty = parse_number(row.get("qty"))
        if grade not in KNOWN_GRADES:
            _flag(flags, "UNKNOWN_GRADE", "warning", grade_raw or "(blank)",
                  f"Sorting grade '{grade_raw}' is not one of {', '.join(KNOWN_GRADES)}; "
                  "kept as-is in totals.",
                  f"বাছাইয়ের গ্রেড '{grade_raw}' পরিচিত গ্রেডের মধ্যে নেই; হিসাবের মধ্যে আলাদা রাখা হয়েছে।",
                  qty)
        sorted_by_grade[grade] += qty
    sorted_total = sum(sorted_by_grade.values())
    saleable_sorted = sum(sorted_by_grade.get(g, 0.0) for g in SALEABLE_GRADES)

    # ---- Sales ----------------------------------------------------------
    sold_by_grade: Dict[str, float] = defaultdict(float)
    rates_by_grade: Dict[str, List[float]] = defaultdict(list)
    buyers: Dict[str, dict] = {}
    sales_value_total = 0.0
    sales_paid_total = 0.0
    sale_rows: List[dict] = []
    for row in sales:
        buyer = (row.get("buyer") or "unknown").strip()
        grade = canonical_grade(row.get("grade"))
        qty = parse_number(row.get("qty"))
        rate = parse_number(row.get("rate_per_1000"))
        paid = parse_number(row.get("paid"))
        value = qty / 1000 * rate
        sold_by_grade[grade] += qty
        if rate:
            rates_by_grade[grade].append(rate)
        sales_value_total += value
        sales_paid_total += paid
        entry = buyers.setdefault(buyer, {"buyer": buyer, "qty": 0.0, "value": 0.0, "paid": 0.0})
        entry["qty"] += qty
        entry["value"] += value
        entry["paid"] += paid
        sale_rows.append({"buyer": buyer, "grade": grade, "qty": qty,
                          "rate_per_1000": rate, "value": value, "paid": paid,
                          "date": (row.get("date") or "").strip()})

    for grade, rates in rates_by_grade.items():
        if len(rates) < 3:
            continue
        median_rate = statistics.median(rates)
        for sale in sale_rows:
            if (sale["grade"] == grade and sale["rate_per_1000"]
                    and sale["rate_per_1000"] < median_rate * low_rate_factor):
                shortfall = sale["qty"] / 1000 * (median_rate - sale["rate_per_1000"])
                _flag(flags, "RATE_BELOW_GRADE_MEDIAN", "warning", sale["buyer"],
                      f"{grade}-grade sale to {sale['buyer']} at Tk {indian_format(sale['rate_per_1000'])}"
                      f"/1,000 vs grade median Tk {indian_format(median_rate)}/1,000 "
                      f"(about Tk {indian_format(shortfall)} below median value).",
                      f"{sale['buyer']}-এর কাছে {grade} গ্রেড বিক্রি প্রতি ১,০০০-এ "
                      f"{indian_format(sale['rate_per_1000'])} টাকায়, গ্রেডের মধ্যমা "
                      f"{indian_format(median_rate)} টাকা (মধ্যমা মূল্যের চেয়ে প্রায় "
                      f"{indian_format(shortfall)} টাকা কম)।",
                      shortfall)

    buyer_list = []
    for entry in buyers.values():
        due = entry["value"] - entry["paid"]
        bricks_owed = 0.0
        if due < 0 and entry["qty"] and entry["value"]:
            bricks_owed = abs(due) / (entry["value"] / entry["qty"])
        buyer_list.append({
            "buyer": entry["buyer"],
            "qty": entry["qty"],
            "value": round(entry["value"], 2),
            "paid": round(entry["paid"], 2),
            "due": round(max(due, 0.0), 2),
            "advance_held": round(max(-due, 0.0), 2),
            "bricks_owed_approx": round(bricks_owed),
        })
        if due > 0:
            _flag(flags, "BUYER_DUE", "warning", entry["buyer"],
                  f"Buyer {entry['buyer']} still owes Tk {indian_format(due)} "
                  f"(sold Tk {indian_format(entry['value'])}, paid Tk {indian_format(entry['paid'])}).",
                  f"ক্রেতা {entry['buyer']}-এর কাছে বাকি {indian_format(due)} টাকা "
                  f"(বিক্রি {indian_format(entry['value'])} টাকা, জমা {indian_format(entry['paid'])} টাকা)।",
                  due)
        elif due < 0:
            _flag(flags, "ADVANCE_BRICKS_OWED", "info", entry["buyer"],
                  f"Buyer {entry['buyer']} has paid Tk {indian_format(abs(due))} beyond delivered "
                  f"value — roughly {indian_format(round(bricks_owed))} bricks still owed to them.",
                  f"ক্রেতা {entry['buyer']} ডেলিভারির মূল্যের চেয়ে {indian_format(abs(due))} টাকা বেশি "
                  f"দিয়েছেন — তাঁকে প্রায় {indian_format(round(bricks_owed))}টি ইট এখনো দিতে হবে।",
                  abs(due))
    buyer_list.sort(key=lambda b: b["due"], reverse=True)

    # ---- Mass balance ---------------------------------------------------
    green_stock = moulded_total - loaded_total
    in_kiln = loaded_total - unloaded_total
    unsorted = unloaded_total - sorted_total
    if moulding and kiln and loaded_total > moulded_total:
        _flag(flags, "LOADED_MORE_THAN_MOULDED", "critical", "kiln",
              f"Loaded into kiln {indian_format(loaded_total)} > moulded "
              f"{indian_format(moulded_total)} — green-brick count or loading count is wrong.",
              f"ভাটায় তোলা {indian_format(loaded_total)} > ছাঁচে তৈরি {indian_format(moulded_total)} "
              "— কাঁচা ইটের বা তোলার হিসাব ভুল আছে।",
              loaded_total - moulded_total)
    if kiln and sorting and sorted_total > unloaded_total:
        _flag(flags, "SORTED_MORE_THAN_UNLOADED", "critical", "sorting",
              f"Sorted {indian_format(sorted_total)} > unloaded {indian_format(unloaded_total)} "
              "— sorting count exceeds what came out of the kiln.",
              f"বাছাই {indian_format(sorted_total)} > নামানো {indian_format(unloaded_total)} "
              "— ভাটা থেকে নামানোর চেয়ে বাছাই বেশি দেখাচ্ছে।",
              sorted_total - unloaded_total)

    yard_stock: Dict[str, float] = {}
    for grade in sorted(set(sorted_by_grade) | set(sold_by_grade)):
        stock = sorted_by_grade.get(grade, 0.0) - sold_by_grade.get(grade, 0.0)
        yard_stock[grade] = stock
        if sorting and sales and stock < 0:
            _flag(flags, "OVERSOLD_GRADE", "critical", grade,
                  f"Sold {indian_format(sold_by_grade[grade])} {grade}-grade but only "
                  f"{indian_format(sorted_by_grade.get(grade, 0.0))} sorted — oversold by "
                  f"{indian_format(abs(stock))}, or sorting/sales rows are missing.",
                  f"{grade} গ্রেড বিক্রি {indian_format(sold_by_grade[grade])} কিন্তু বাছাই মাত্র "
                  f"{indian_format(sorted_by_grade.get(grade, 0.0))} — {indian_format(abs(stock))}টি "
                  "বেশি বিক্রি দেখাচ্ছে, অথবা বাছাই/বিক্রির এন্ট্রি বাদ পড়েছে।",
                  abs(stock))

    first_class_yield_pct = None
    if sorted_total:
        first_class_yield_pct = round(sorted_by_grade.get("first", 0.0) / sorted_total * 100, 2)
        if first_class_min_pct is not None and first_class_yield_pct < first_class_min_pct:
            _flag(flags, "LOW_FIRST_CLASS_YIELD", "warning", "sorting",
                  f"First-class yield {first_class_yield_pct}% of sorted is below your "
                  f"{first_class_min_pct}% floor — check clay, moulding, or firing.",
                  f"বাছাইয়ের মধ্যে প্রথম শ্রেণির হার {first_class_yield_pct}%, আপনার নির্ধারিত "
                  f"{first_class_min_pct}%-এর নিচে — মাটি, ছাঁচ বা পোড়ানো যাচাই করুন।")
    broken_pct = round(sorted_by_grade.get("broken", 0.0) / sorted_total * 100, 2) if sorted_total else None
    jhama_pct = round(sorted_by_grade.get("jhama", 0.0) / sorted_total * 100, 2) if sorted_total else None
    saleable_of_moulded_pct = (
        round(saleable_sorted / moulded_total * 100, 2) if moulded_total else None
    )

    # ---- Labour / sardar dadon ------------------------------------------
    labour_list: List[dict] = []
    labour_groups = set()
    for row in labour:
        group = (row.get("group") or "unknown").strip()
        labour_groups.add(group)
        rate = parse_number(row.get("rate_per_1000"))
        dadon = parse_number(row.get("dadon_given"))
        paid = parse_number(row.get("paid"))
        moulded = moulded_by_group.get(group, 0.0)
        earned = moulded / 1000 * rate
        taken = dadon + paid
        balance_due = earned - taken
        labour_list.append({
            "group": group,
            "moulded": moulded,
            "rate_per_1000": rate,
            "earned": round(earned, 2),
            "dadon_given": dadon,
            "paid": paid,
            "balance_due_to_group": round(max(balance_due, 0.0), 2),
            "overpaid": round(max(-balance_due, 0.0), 2),
            "dadon_recovery_pct": round(min(earned, dadon) / dadon * 100, 2) if dadon else None,
        })
        if group not in moulded_by_group:
            _flag(flags, "LABOUR_WITHOUT_MOULDING", "warning", group,
                  f"Labour row for '{group}' but no moulding recorded under that name — "
                  "check spelling against the moulding register.",
                  f"'{group}'-এর মজুরির এন্ট্রি আছে কিন্তু এই নামে ছাঁচের হিসাব নেই — "
                  "ছাঁচের খাতার নামের বানান মিলিয়ে দেখুন।",
                  taken)
        elif balance_due < 0:
            _flag(flags, "LABOUR_OVERPAID", "warning", group,
                  f"Group {group}: dadon + payments Tk {indian_format(taken)} exceed earnings "
                  f"Tk {indian_format(earned)} by Tk {indian_format(abs(balance_due))} — "
                  "unrecovered dadon at risk if the group leaves.",
                  f"দল {group}: দাদন + পরিশোধ {indian_format(taken)} টাকা, আয় "
                  f"{indian_format(earned)} টাকা — {indian_format(abs(balance_due))} টাকা বেশি দেওয়া; "
                  "দল চলে গেলে এই দাদন ফেরত পাওয়া ঝুঁকিতে।",
                  abs(balance_due))
    for group in moulded_by_group:
        if labour and group not in labour_groups:
            _flag(flags, "MOULDING_WITHOUT_LABOUR", "warning", group,
                  f"Group '{group}' moulded {indian_format(moulded_by_group[group])} bricks but has "
                  "no labour/dadon row — their hisab cannot be settled.",
                  f"'{group}' দল {indian_format(moulded_by_group[group])}টি ইট ছাঁচে তৈরি করেছে কিন্তু "
                  "মজুরি/দাদনের এন্ট্রি নেই — তাদের হিসাব মেলানো যাবে না।",
                  moulded_by_group[group])
    labour_list.sort(key=lambda item: item["overpaid"], reverse=True)

    # ---- Pace / season projection ---------------------------------------
    window_start = today - timedelta(days=13)
    recent = sum(qty for day, qty in moulding_by_day.items() if window_start <= day <= today)
    pace_per_day = round(recent / 14, 2) if moulding_by_day else None
    projection = None
    if season_end and pace_per_day is not None and season_end > today:
        days_left = (season_end - today).days
        projection = {
            "season_end": season_end.isoformat(),
            "days_left": days_left,
            "pace_per_day_last_14d": pace_per_day,
            "projected_additional_moulded": round(pace_per_day * days_left),
            "projected_season_moulded": round(moulded_total + pace_per_day * days_left),
        }

    flags.sort(key=lambda f: ({"critical": 0, "warning": 1, "info": 2}[f["severity"]], f["code"]))
    severity_counts = {level: sum(1 for f in flags if f["severity"] == level)
                       for level in ("critical", "warning", "info")}

    return {
        "tool": "ita-bhata-guard",
        "version": __version__,
        "today": today.isoformat(),
        "summary": {
            "moulded_total": moulded_total,
            "loaded_total": loaded_total,
            "unloaded_total": unloaded_total,
            "green_stock": green_stock,
            "in_kiln": in_kiln,
            "unsorted": unsorted,
            "sorted_total": sorted_total,
            "saleable_sorted": saleable_sorted,
            "sorted_by_grade": dict(sorted(sorted_by_grade.items())),
            "sold_by_grade": dict(sorted(sold_by_grade.items())),
            "yard_stock_by_grade": dict(sorted(yard_stock.items())),
            "first_class_yield_pct_of_sorted": first_class_yield_pct,
            "broken_pct_of_sorted": broken_pct,
            "jhama_pct_of_sorted": jhama_pct,
            "saleable_pct_of_moulded": saleable_of_moulded_pct,
            "coal_kg_total": coal_kg_total,
            "coal_cost_total": coal_cost_total,
            "coal_kg_per_1000_loaded_median": round(coal_median, 2) if coal_median else None,
            "coal_cost_per_1000_saleable": (
                round(coal_cost_total / (saleable_sorted / 1000), 2)
                if coal_cost_total and saleable_sorted else None
            ),
            "sales_value_total": round(sales_value_total, 2),
            "sales_paid_total": round(sales_paid_total, 2),
            "buyer_due_total": round(sum(b["due"] for b in buyer_list), 2),
            "advance_held_total": round(sum(b["advance_held"] for b in buyer_list), 2),
            "labour_balance_due_total": round(sum(i["balance_due_to_group"] for i in labour_list), 2),
            "labour_overpaid_total": round(sum(i["overpaid"] for i in labour_list), 2),
            "moulding_pace_per_day_last_14d": pace_per_day,
        },
        "rounds": rounds,
        "buyers": buyer_list,
        "labour": labour_list,
        "projection": projection,
        "flags": flags,
        "flag_counts": severity_counts,
    }


def flags_to_csv(flags: Iterable[dict]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["code", "severity", "subject", "amount", "detail_en", "detail_bn"])
    for flag in flags:
        writer.writerow([flag["code"], flag["severity"], flag["subject"],
                         flag["amount"], flag["detail_en"], flag["detail_bn"]])
    return buffer.getvalue()


def render_text(report: dict, lang: str = "en") -> str:
    bn = lang == "bn"
    s = report["summary"]
    lines: List[str] = []
    lines.append("ইটা-ভাটা গার্ড — মৌসুমের হিসাব যাচাই" if bn
                 else "ita-bhata-guard — brick-field season audit")
    lines.append(("তারিখ: " if bn else "Date: ") + report["today"])
    lines.append("")
    lines.append("== " + ("ইটের হিসাব (ভর-ভারসাম্য)" if bn else "Brick mass balance") + " ==")
    rows = [
        ("ছাঁচে তৈরি (কাঁচা)" if bn else "Moulded (green)", s["moulded_total"]),
        ("ভাটায় তোলা" if bn else "Loaded into kiln", s["loaded_total"]),
        ("ভাটা থেকে নামানো" if bn else "Unloaded", s["unloaded_total"]),
        ("মাঠে কাঁচা মজুদ" if bn else "Green stock in field", s["green_stock"]),
        ("ভাটার ভিতরে" if bn else "Still in kiln", s["in_kiln"]),
        ("বাছাই বাকি" if bn else "Unloaded, not yet sorted", s["unsorted"]),
        ("মোট বাছাই" if bn else "Sorted total", s["sorted_total"]),
        ("বিক্রিযোগ্য বাছাই" if bn else "Saleable sorted", s["saleable_sorted"]),
    ]
    for label, value in rows:
        lines.append(f"  {label}: {indian_format(value)}")
    if s["yard_stock_by_grade"]:
        lines.append("  " + ("ইয়ার্ডে মজুদ (গ্রেড অনুযায়ী):" if bn else "Yard stock by grade:"))
        for grade, qty in s["yard_stock_by_grade"].items():
            lines.append(f"    {grade}: {indian_format(qty)}")
    lines.append("")
    lines.append("== " + ("মান ও কয়লা" if bn else "Quality & coal") + " ==")
    quality = [
        ("প্রথম শ্রেণির হার (বাছাইয়ের %)" if bn else "First-class yield (% of sorted)",
         s["first_class_yield_pct_of_sorted"]),
        ("ভাঙা (% বাছাই)" if bn else "Broken (% of sorted)", s["broken_pct_of_sorted"]),
        ("ঝামা (% বাছাই)" if bn else "Jhama (% of sorted)", s["jhama_pct_of_sorted"]),
        ("বিক্রিযোগ্য (ছাঁচের %)" if bn else "Saleable (% of moulded)", s["saleable_pct_of_moulded"]),
        ("কয়লা কেজি/১,০০০ তোলা (মধ্যমা)" if bn else "Coal kg/1,000 loaded (median)",
         s["coal_kg_per_1000_loaded_median"]),
        ("কয়লার খরচ টাকা/১,০০০ বিক্রিযোগ্য" if bn else "Coal cost Tk/1,000 saleable",
         s["coal_cost_per_1000_saleable"]),
    ]
    for label, value in quality:
        lines.append(f"  {label}: {'—' if value is None else indian_format(value)}")
    lines.append("")
    lines.append("== " + ("টাকার হিসাব" if bn else "Money") + " ==")
    money = [
        ("মোট বিক্রি (টাকা)" if bn else "Sales value (Tk)", s["sales_value_total"]),
        ("মোট জমা (টাকা)" if bn else "Sales paid (Tk)", s["sales_paid_total"]),
        ("ক্রেতাদের বাকি (টাকা)" if bn else "Buyer dues (Tk)", s["buyer_due_total"]),
        ("ক্রেতাদের অগ্রিম হাতে (টাকা)" if bn else "Buyer advances held (Tk)", s["advance_held_total"]),
        ("শ্রমিক দলকে বাকি (টাকা)" if bn else "Labour balance due (Tk)", s["labour_balance_due_total"]),
        ("শ্রমিককে বেশি দেওয়া/অনাদায়ী দাদন (টাকা)" if bn else "Labour overpaid / unrecovered dadon (Tk)",
         s["labour_overpaid_total"]),
    ]
    for label, value in money:
        lines.append(f"  {label}: {indian_format(value)}")
    if report["projection"]:
        p = report["projection"]
        lines.append("")
        lines.append("== " + ("মৌসুমের পূর্বাভাস" if bn else "Season projection") + " ==")
        lines.append(
            f"  {'গতি (শেষ ১৪ দিন, প্রতিদিন)' if bn else 'Pace (last 14 days, per day)'}: "
            f"{indian_format(p['pace_per_day_last_14d'])}"
        )
        lines.append(
            f"  {'মৌসুম শেষে সম্ভাব্য মোট ছাঁচ' if bn else 'Projected season moulded by'} "
            f"{p['season_end']}: {indian_format(p['projected_season_moulded'])}"
        )
    lines.append("")
    counts = report["flag_counts"]
    lines.append("== " + ("সতর্কতা" if bn else "Flags") +
                 f" (critical {counts['critical']}, warning {counts['warning']}, info {counts['info']}) ==")
    if not report["flags"]:
        lines.append("  " + ("কোনো সমস্যা পাওয়া যায়নি।" if bn else "No problems found."))
    for flag in report["flags"]:
        detail = flag["detail_bn"] if bn else flag["detail_en"]
        lines.append(f"  [{flag['severity'].upper()}] {flag['code']} — {detail}")
    return "\n".join(lines) + "\n"
