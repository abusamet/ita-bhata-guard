# Changelog

## 0.1.0 — 2026-12-30

- Initial release.
- Offline season audit from five CSV registers: moulding, kiln rounds,
  sorting, sales, labour.
- Mass-balance checks (moulded → loaded → unloaded → sorted → sold),
  yard stock by grade, first-class/broken/jhama yields.
- Coal kg per 1,000 loaded with median-outlier flag, coal cost per
  1,000 saleable bricks.
- Sardar dadon recovery and labour overpayment flags; buyer dues and
  advance-bricks-owed estimates; below-median sale-rate flag.
- Moulding pace (last 14 days) and season-end projection.
- English/Bangla text reports with lakh grouping, JSON and flags CSV
  output, `--strict` / `--strict-warnings` exit codes, `init` templates.
- Bangla-digit and lakh-word number parsing; grade aliases
  (1st/2nd/3rd, overburnt, bhanga, adha).
