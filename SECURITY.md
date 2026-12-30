# Security

`ita-bhata-guard` is an offline, standard-library-only tool. It reads
the CSV files you point it at, writes only the reports you ask for, and
makes no network requests. It needs no API keys, passwords, or `.env`
values.

Your registers contain commercially sensitive figures (dadon, buyer
dues, rates). Keep them out of public repositories: the bundled
`examples/` data is fictional, and `.gitignore` excludes generated
reports, but your own CSVs are your responsibility.

To report a vulnerability, open a GitHub issue describing the problem
without attaching real register data.
