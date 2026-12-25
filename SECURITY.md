# Security

## Reporting a vulnerability

Please report security issues privately through GitHub: on the repository page, open **Security → Report a vulnerability**. Don't open a public issue. You should get a reply within a week.

In scope: anything in this repository that could leak credentials, run untrusted code unexpectedly, or harm a machine it runs on, including the model harness, the notebooks, and the fault-injection kit.

## Secrets

API keys are read from environment variables and never written to files. Every commit is scanned by gitleaks, in the pre-commit hook and in CI. If you find a committed secret, report it privately as above.

## Fault injection

`projects/firstfault/inject/` deliberately breaks things: it kills processes, fills disks, delays and blocks network traffic. Run it only on machines you own or are explicitly authorized to test, never on shared or production systems. Read its README before running anything.
