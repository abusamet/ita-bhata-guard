<p align="center"><img src="assets/banner.svg" alt="ita-bhata-guard banner" width="100%"></p>

# ita-bhata-guard

**Offline season-hisab audit for Bangladesh brick fields (ita bhata) — prove the moulded → fired → sorted → sold brick balance, catch coal leaks per 1,000, unrecovered sardar dadon, and buyer dues before the season ends in an argument.**

<p align="center">
  <img src="https://img.shields.io/badge/license-MIT-green" alt="License MIT">
  <img src="https://img.shields.io/badge/CI-GitHub%20Actions-blue" alt="CI">
  <img src="https://img.shields.io/badge/version-0.1.0-orange" alt="Version 0.1.0">
  <img src="https://img.shields.io/badge/python-%3E%3D3.9-blue" alt="Python >=3.9">
  <img src="https://img.shields.io/badge/PRs-welcome-brightgreen" alt="PRs Welcome">
</p>

## Why This Exists

A brick field runs on registers through one short dry season: raw
(green) bricks counted per moulding group, dadon advanced to sardars,
kiln rounds loaded and unloaded, sorted first/second/third class,
half, jhama and broken, coal by the truck, and sales against buyer
advances taken before the season even opened. Commercial bhata apps
exist, but the owner who still runs a paper khata — or a spreadsheet —
has no independent check that the registers agree with each other.

That is the gap `ita-bhata-guard` fills. It is not another management
app. It audits the five registers you already keep, as CSV, and answers
the questions that decide whether the season made money:

- Do the bricks balance? Moulded vs loaded vs unloaded vs sorted vs
  sold, with green stock, in-kiln, unsorted, and yard stock by grade.
- Which kiln round burned abnormal coal per 1,000 bricks?
- Whose dadon is not yet recovered by moulding earnings?
- Which buyer still owes money — and which buyer paid an advance for
  bricks you still owe them?

Fully offline, standard-library only, English or Bangla reports with
lakh grouping (5,20,000 — not 520,000). Numbers may be typed with
Bangla digits or lakh words (`2.5 lakh`) in the CSVs.

## Key Features

- **Mass-balance proof** — `LOADED_MORE_THAN_MOULDED`,
  `UNLOADED_MORE_THAN_LOADED`, `SORTED_MORE_THAN_UNLOADED`, and
  `OVERSOLD_GRADE` critical flags when a register cannot be true.
- **Yard stock by grade** — first, second, third, half, jhama, broken
  (aliases `1st/2nd/3rd`, `overburnt`, `bhanga`, `adha` understood),
  plus first-class yield, broken %, jhama %, and saleable % of moulded.
- **Coal discipline** — kg per 1,000 loaded per round, season median,
  `COAL_OUTLIER` rounds (configurable factor), and coal cost per 1,000
  saleable bricks.
- **Sardar dadon recovery** — earnings from moulded count × your rate,
  `LABOUR_OVERPAID` when dadon + payments exceed earnings, balance due
  per group, and name-mismatch flags between registers.
- **Buyer hisab** — `BUYER_DUE` per buyer, `ADVANCE_BRICKS_OWED` with
  the approximate bricks still owed against an advance, and
  `RATE_BELOW_GRADE_MEDIAN` for sales priced far under the grade's own
  median rate.
- **Season pace** — moulding per day over the last 14 days and a
  projected season total against your `--season-end` date, so advance
  orders can be checked against what you can actually mould.
- **EN/BN text, JSON, flags CSV**, `--strict` / `--strict-warnings`
  exit codes for weekly automation, and an `init` command that writes
  template registers.

## Architecture

<p align="center"><img src="assets/architecture.svg" alt="Architecture diagram" width="100%"></p>

Flow: five munshi CSV registers → audit engine (mass balance, coal,
dadon, buyer hisab, pace) → EN/Bangla text, JSON, and flags-CSV
reports. No network, no database, no third-party dependencies.

## Quick Start

Requires Python 3.9+. Clone the repository, then run the bundled
fictional example:

```bash
git clone https://github.com/abusamet/ita-bhata-guard.git
cd ita-bhata-guard
python -m ita_bhata_guard audit \
  --moulding examples/moulding.csv \
  --kiln examples/kiln.csv \
  --sorting examples/sorting.csv \
  --sales examples/sales.csv \
  --labour examples/labour.csv \
  --today 2026-12-30 --season-end 2027-02-28
```

Verified output (abridged):

```text
ita-bhata-guard — brick-field season audit
Date: 2026-12-30

== Brick mass balance ==
  Moulded (green): 5,20,000
  Loaded into kiln: 4,60,000
  Unloaded: 4,00,000
  Green stock in field: 60,000
  Still in kiln: 60,000
  ...
== Flags (critical 0, warning 6, info 1) ==
  [WARNING] BUYER_DUE — Buyer Dhaka Builders (fictional) still owes Tk 4,20,000 ...
  [WARNING] COAL_OUTLIER — Round R3 burned 180.0 kg coal per 1,000 loaded vs season median 130.0 kg ...
  [WARNING] LABOUR_OVERPAID — Group Karim Sardar group (fictional): dadon + payments Tk 1,90,000 exceed earnings Tk 1,71,000 by Tk 19,000 ...
  [INFO] ADVANCE_BRICKS_OWED — Buyer Padma Housing (fictional) has paid Tk 1,08,000 beyond delivered value — roughly 8,182 bricks still owed to them.
```

Start your own registers from templates, and get a Bangla report with
machine-readable outputs:

```bash
python -m ita_bhata_guard init my-bhata
python -m ita_bhata_guard audit \
  --moulding my-bhata/moulding.csv --kiln my-bhata/kiln.csv \
  --sorting my-bhata/sorting.csv --sales my-bhata/sales.csv \
  --labour my-bhata/labour.csv \
  --lang bn --json report.json --csv flags.csv --strict
```

### Register formats

| File | Columns |
| --- | --- |
| `moulding.csv` | `date, group, moulded` |
| `kiln.csv` | `round_id, loaded_date, loaded, unloaded_date, unloaded, coal_kg, coal_cost` |
| `sorting.csv` | `date, grade, qty` |
| `sales.csv` | `date, buyer, grade, qty, rate_per_1000, paid` |
| `labour.csv` | `group, rate_per_1000, dadon_given, paid` |

Any subset of registers may be supplied; checks that need a missing
register simply do not run. Group names must be spelled identically in
`moulding.csv` and `labour.csv` — mismatches are flagged, not guessed.

Useful options: `--coal-outlier-factor` (default 1.25),
`--low-rate-factor` (default 0.8), `--round-max-days` (default 21),
`--first-class-min-pct`, `--today`, `--season-end`.

## Agentic Prompts & Automation

- [`prompts/system_agent.md`](prompts/system_agent.md) — a ready-to-use
  system prompt that turns an AI agent into a season auditor working
  only from the JSON report: critical flags first, neutral coal
  checks, no invented prices or legal claims, owner sends every
  message themselves.
- [`prompts/automation_workflow.md`](prompts/automation_workflow.md) —
  a weekly hisab routine: export registers, run with `--strict`,
  archive the JSON, trend yield/coal/dues across the season, and check
  advance orders against the moulding projection before season end.

## Limitations

- This is an audit of your registers, not a kiln controller or a full
  bhata management system; if a count was never written down, the tool
  can only show that the books disagree.
- All rates, wages, and coal figures come from your CSVs. The tool
  ships no market prices, wage norms, or legal/environmental rules,
  and thresholds are yours to set.
- Advance-bricks-owed is an approximation at the buyer's average
  realised rate, not a delivery schedule.
- Not published on PyPI; run it from a clone as shown above.

## Roadmap

- Per-round sorting attribution (which round produced which grades).
- Buyer advance delivery schedule against yard stock by grade.
- Rain-day moulding loss log and green-stock ageing.
- Optional Bangla CSV headers.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Standard-library only, offline,
fictional sample data, and a test for every new flag.

## License

MIT — see [LICENSE](LICENSE). Copyright (c) 2026 Abu Samet Ibna Haque.
