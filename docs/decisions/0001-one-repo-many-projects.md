# 0001. One repo; a separate clean repo per paper

2026-11-01. Accepted.

Later projects (fault injection, auto-remediation) will reuse the event format, parsers, and statistics, so it's one repo with shared code in `core/` and one folder per project.

When a paper is submitted, its code, generator, and saved predictions get copied into a separate public repo with a DOI. Reviewers shouldn't have to wade through unrelated work in progress, and a double-blind copy can be anonymized on its own.

So `core/` must not import from `projects/`.
