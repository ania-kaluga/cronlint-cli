# cronlint-cli

Cronlint is a small static analyser for crontab files. Each five-field
expression (and the common @daily style macros) is expanded into the set of
minutes at which it fires; the tool then reports pairs of entries that land
on the same minute or sit within a configurable window of each other.
Malformed fields are reported with their source line numbers.

    PYTHONPATH=src python -m cronlint examples/crontab.txt --window 60

Exit codes: 0 clean, 1 overlaps found, 2 unreadable file or syntax error.
Pass --json for a machine readable report.

Tests run with `python -m unittest discover -s tests`.
