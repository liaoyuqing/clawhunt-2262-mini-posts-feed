# Check reports

Every file in this directory is written by the test suite, not by hand. The
measured numbers come from the run that produced the log, so regenerating
them is a single command:

```
pytest -q
```

With `EVIDENCE_DIR=docs/checks` the five AC reports are rewritten with the
values observed in that run. On Windows PowerShell set the variable first:

```
$env:EVIDENCE_DIR = 'docs/checks'
pytest -q
```

The suite prints only the database dialect and server version, never the
connection string, so the reports stay free of credentials and hosts.
