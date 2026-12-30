# Automation workflow — weekly bhata hisab check

A repeatable weekly routine for the owner or munshi, designed for an
AI agent with shell access or a simple scheduled script.

## Weekly (same weekday, after the weekly payment hisab)

1. Export or update the five registers: `moulding.csv`, `kiln.csv`,
   `sorting.csv`, `sales.csv`, `labour.csv`. Keep group names spelled
   identically in moulding and labour files.
2. Run the audit in Bangla with machine-readable outputs:

   ```bash
   python -m ita_bhata_guard audit \
     --moulding moulding.csv --kiln kiln.csv --sorting sorting.csv \
     --sales sales.csv --labour labour.csv \
     --lang bn --json report.json --csv flags.csv --strict
   ```

3. If the exit code is 2, a critical mass-balance flag exists: stop and
   reconcile the named register before paying wages or loading the next
   round. Do not "fix" counts by editing history without noting why.
4. Read `flags.csv` warnings in this order: `LABOUR_OVERPAID` (dadon at
   risk), `BUYER_DUE` (cash stuck), `COAL_OUTLIER` (fuel leak),
   `ROUND_STUCK` (kiln time lost), `RATE_BELOW_GRADE_MEDIAN`.
5. Archive `report.json` with the week date (for example
   `reports/2026-12-30.json`) so first-class yield, coal kg/1,000, and
   dues can be trended across the season.
6. Before season end, add `--season-end YYYY-MM-DD` and compare the
   projected moulded total against buyer advances already taken
   (`ADVANCE_BRICKS_OWED`) so advance bricks are actually deliverable.

## Guardrails

- The tool is offline and read-only over the CSVs; it never edits a
  register, sends a message, or moves money.
- Any message to a buyer or sardar drafted from a report is sent by the
  owner personally, after checking the amount against the paper khata.
