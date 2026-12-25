# Hadoop notebook results

CPU execution of the repository data-check notebook, with Windows-compatible setup. No model inference; the optional Spark scan was skipped.

## Coverage

| Original label | Applications | Median physical lines | Min–max |
|---|---:|---:|---:|
| Normal | 11 | 2121 | 1800–3996 |
| Machine down | 28 | 3365 | 1856–8230 |
| Network disconnection | 7 | 3628 | 1914–100648 |
| Disk full | 9 | 3365 | 1738–4011 |

All 55 labeled applications have files; no applications with files lack labels.

![Label coverage](label_coverage.png)

![Incident sizes](incident_sizes.png)

## Interpretation

The network-disconnection group includes much longer logs. These are physical lines, including continuations, not parsed events or independent failures. Label imbalance and variable context sizes must be considered before model evaluation.

The [label-quality discussion](https://github.com/logpai/loghub/issues/56) proposes six PageRank label corrections. The maintainer acknowledged potential errors but did not reproduce the analysis. This report retains original labels; a closed issue does not establish that the dataset was corrected. Cause accuracy should not be reported against these labels without an explicit audit policy.

## Reproduce

From the repository root:

```bash
python -m pip install -e ".[notebooks]"
python scripts/fetch_loghub.py Hadoop
python scripts/run_data_check_local.py
```

See [summary.json](summary.json) for aggregate measurements and the input-tree fingerprint, and [executed notebook](data_check.executed.ipynb) for cell outputs. Raw logs and error excerpts remain under ignored data/ and runs/.

Source: Loghub, Zhu et al., ISSRE 2023, [dataset record](https://zenodo.org/records/8196385). These results describe Hadoop MapReduce logs; they do not establish Spark diagnosis accuracy.
