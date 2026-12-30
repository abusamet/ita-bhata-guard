# Contributing

Thanks for helping brick-field owners keep a clean season hisab.

- Keep the tool standard-library only and fully offline; no network
  calls, no telemetry, no new runtime dependencies.
- New checks must be explainable from the registers alone. Do not hard
  code market prices, wage rates, coal norms, or legal requirements —
  thresholds belong in CLI options with sensible defaults.
- Sample data must be obviously fictional. Never commit a real bhata's
  registers, buyer names, phone numbers, or payment details.
- Add a test for every new flag or calculation in `tests/`, and run
  `python -m unittest discover -s tests` before opening a pull request.
- Bangla report strings should be plain, respectful Bangla that a
  munshi can read aloud; keep numbers in lakh grouping.
