"""Execute the Hadoop notebook locally and publish aggregate charts (no raw logs)."""
import json
import hashlib
import platform
import statistics
from pathlib import Path
import nbformat
from nbclient import NotebookClient

ROOT = Path(__file__).resolve().parents[1]
run = ROOT / 'runs/data-check'
run.mkdir(parents=True, exist_ok=True)
nb = nbformat.read(ROOT / 'projects/firstfault/notebooks/data_check.ipynb', 4)
nb.cells[0].source = '# FirstFault Hadoop data check: local execution\n\nExecuted on CPU. Aggregate audit only; no model inference. Optional Spark scan skipped. Raw logs and excerpts are excluded from published outputs.'
nb.cells[1].source = '''import os, re, json, collections, subprocess, textwrap, pathlib
ROOT = pathlib.Path.cwd()
DATA = ROOT / 'data/raw/loghub/Hadoop'
assert DATA.exists(), 'Run python scripts/fetch_loghub.py Hadoop first'
'''
for cell in nb.cells:
    if cell.cell_type == 'code':
        cell.source = cell.source.replace("pathlib.Path('hadoop')", 'DATA')
nb.cells[3].source = nb.cells[3].source.replace('print(raw[:3000])', "print('Label file found')")
nb.cells[3].source = nb.cells[3].source.replace('print(label_files)', "print('Label files:', len(label_files))")
nb.cells[7].source = "print('Raw error examples retained locally; omitted from publication.')"
nb.cells[9].source = '''import requests
response = requests.get('https://api.github.com/repos/logpai/loghub/issues/56', timeout=30)
response.raise_for_status()
r = response.json()
print(r.get('title'), r.get('state'))
comments_response = requests.get(r['comments_url'], timeout=30)
comments_response.raise_for_status()
issue_comments = comments_response.json()
pathlib.Path('runs/data-check/issue56.json').write_text(json.dumps({'issue':r, 'comments':issue_comments}), encoding='utf-8')
'''
nb.cells[11].source = "RUN_SPARK = False\nspark_counts, spark_examples = {}, {}\nprint('Optional Spark scan skipped; Hadoop-only run.')"
nb.cells[13].source = nb.cells[13].source.split('from google.colab')[0].replace("open('data_summary.json', 'w')", "open('runs/data-check/data_summary.json', 'w', encoding='utf-8')")
nb.metadata.kernelspec = {'display_name':'Python 3','language':'python','name':'python3'}
NotebookClient(nb, timeout=600, kernel_name='python3', resources={'metadata':{'path':str(ROOT)}}).execute()
nbformat.write(nb, run / 'executed.ipynb')
summary = json.loads((run / 'data_summary.json').read_text(encoding='utf-8'))
summary['hadoop'].pop('example_first_errors', None)
summary['issue_56'].pop('body', None)
summary['scope'] = 'Hadoop descriptive data audit; no model inference; optional Spark scan not run.'
assert sum(summary['hadoop']['label_counts'].values()) == summary['hadoop']['jobs_with_files']
assert not summary['hadoop']['labeled_without_files'] and not summary['hadoop']['unlabeled_with_files']
digest = hashlib.sha256()
for path in sorted((ROOT / 'data/raw/loghub/Hadoop').rglob('*')):
    if path.is_file():
        digest.update(path.relative_to(ROOT / 'data/raw/loghub/Hadoop').as_posix().encode())
        digest.update(hashlib.sha256(path.read_bytes()).digest())
summary['provenance'] = {'source':'https://zenodo.org/records/8196385', 'file_tree_sha256':digest.hexdigest(), 'python':platform.python_version()}
out = ROOT / 'projects/firstfault/notes/data-check'
out.mkdir(parents=True, exist_ok=True)
(out / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
nbformat.write(nb, out / 'data_check.executed.ipynb')
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
labels = summary['hadoop']['label_counts']
fig, ax = plt.subplots(figsize=(11,5))
bars=ax.barh(list(labels), list(labels.values()), color='#2563eb')
ax.bar_label(bars, padding=4)
ax.set_xlabel('Labeled applications')
ax.set_title('Loghub Hadoop: label coverage (not model accuracy)')
fig.tight_layout()
fig.savefig(out / 'label_coverage.png', dpi=140)
plt.close(fig)
groups=summary['hadoop']['lines_by_label']
fig,ax=plt.subplots(figsize=(10,5))
ax.boxplot(list(groups.values()), labels=list(groups), vert=False)
ax.set_xscale('log')
ax.set_xlabel('Physical log lines per application (log scale)')
ax.set_title('Incident size varies by injected-failure label')
fig.tight_layout()
fig.savefig(out / 'incident_sizes.png', dpi=140)
plt.close(fig)
print(json.dumps(summary, indent=2))
rows = ['# Hadoop notebook results', '',
        'CPU execution of the repository data-check notebook, with Windows-compatible setup. No model inference; the optional Spark scan was skipped.', '',
        '## Coverage', '', '| Original label | Applications | Median physical lines | Min–max |', '|---|---:|---:|---:|']
for label, sizes in groups.items():
    rows.append(f'| {label} | {len(sizes)} | {statistics.median(sizes):g} | {min(sizes)}–{max(sizes)} |')
rows += ['', 'All 55 labeled applications have files; no applications with files lack labels.', '',
         '![Label coverage](label_coverage.png)', '', '![Incident sizes](incident_sizes.png)', '',
         '## Interpretation', '',
         'The network-disconnection group includes much longer logs. These are physical lines, including continuations, not parsed events or independent failures. Label imbalance and variable context sizes must be considered before model evaluation.', '',
         'The [label-quality discussion](https://github.com/logpai/loghub/issues/56) proposes six PageRank label corrections. The maintainer acknowledged potential errors but did not reproduce the analysis. This report retains original labels; a closed issue does not establish that the dataset was corrected. Cause accuracy should not be reported against these labels without an explicit audit policy.', '',
         '## Reproduce', '', 'From the repository root:', '', '```bash',
         'python -m pip install -e ".[notebooks]"', 'python scripts/fetch_loghub.py Hadoop', 'python scripts/run_data_check_local.py', '```', '',
         'See [summary.json](summary.json) for aggregate measurements and the input-tree fingerprint, and [executed notebook](data_check.executed.ipynb) for cell outputs. Raw logs and error excerpts remain under ignored data/ and runs/.', '',
         'Source: Loghub, Zhu et al., ISSRE 2023, [dataset record](https://zenodo.org/records/8196385). These results describe Hadoop MapReduce logs; they do not establish Spark diagnosis accuracy.']
(out / 'README.md').write_text('\n'.join(rows) + '\n', encoding='utf-8')
