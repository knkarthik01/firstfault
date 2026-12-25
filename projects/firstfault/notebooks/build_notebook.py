"""Builds data_check.ipynb. Run: python build_notebook.py"""
import nbformat as nbf

nb = nbf.v4.new_notebook()
md, code = nbf.v4.new_markdown_cell, nbf.v4.new_code_cell

nb.cells = [
    md("""# FirstFault data check (run in Google Colab)

**Why Colab:** Zenodo, where Loghub's full logs live, is blocked from the environment that built this repo.

**What this does:**
1. Downloads Loghub **Hadoop** (48.6 MiB) and reads its job labels
2. Summarizes every job: failure label, number of lines, log levels, first error lines
3. Prints Loghub GitHub issue #56, the caveat about the Hadoop labels
4. *(Optional, ~10 min)* Downloads Loghub **Spark** (2.75 GiB) and counts real failure lines

**Output:** `data_summary.json`, downloaded at the end. Commit it to `projects/firstfault/notes/` (it contains counts and short examples, not raw logs).

Loghub is free for research and academic use; cite Zhu et al., ISSRE 2023. Don't redistribute the raw logs."""),
    code("""import os, re, json, collections, subprocess, textwrap, pathlib
ROOT = pathlib.Path('/content/loghub'); ROOT.mkdir(exist_ok=True)
os.chdir(ROOT)
!wget -q "https://zenodo.org/records/8196385/files/Hadoop.zip?download=1" -O Hadoop.zip
!unzip -q -o Hadoop.zip -d hadoop
!find hadoop -maxdepth 2 | head -20
!du -sh hadoop"""),
    md("## 1. Job labels (`abnormal_label.txt`)"),
    code("""label_files = list(pathlib.Path('hadoop').rglob('abnormal_label*'))
print(label_files)
raw = label_files[0].read_text(errors='replace')
print(raw[:3000])"""),
    code("""# Tolerant parser: '###' lines name the workload, lines ending in ':' name the label,
# and any application_<digits>_<digits> after that belongs to the current label.
APP = re.compile(r'application_\\d+_\\d+')
labels, workload, label = {}, None, None
for line in raw.splitlines():
    s = line.strip()
    if not s:
        continue
    if s.startswith('#'):
        workload = s.strip('# ').strip() or workload
        continue
    head = s.split(':')[0].strip() if ':' in s else None
    if head and not APP.search(head):
        label = head
    for app in APP.findall(s):
        labels[app] = {'workload': workload, 'label': label}
counts = collections.Counter((v['workload'], v['label']) for v in labels.values())
for (w, l), n in sorted(counts.items(), key=lambda x: (str(x[0][0]), str(x[0][1]))):
    print(f'{str(w):12s} {str(l):25s} {n}')
print('total labeled applications:', len(labels))"""),
    md("## 2. Per-job summary"),
    code("""LEVEL = re.compile(r'^\\d{4}-\\d{2}-\\d{2} \\d{2}:\\d{2}:\\d{2},\\d{3} (INFO|WARN|ERROR|FATAL|DEBUG)\\b')
jobs = collections.defaultdict(lambda: {'files': 0, 'lines': 0, 'levels': collections.Counter(), 'first_errors': []})
for f in pathlib.Path('hadoop').rglob('*'):
    if not f.is_file():
        continue
    m = APP.search(str(f))
    if not m:
        continue
    j = jobs[m.group(0)]; j['files'] += 1
    for line in f.read_text(errors='replace').splitlines():
        j['lines'] += 1
        lm = LEVEL.match(line)
        if lm:
            j['levels'][lm.group(1)] += 1
            if lm.group(1) in ('ERROR', 'FATAL') and len(j['first_errors']) < 3:
                j['first_errors'].append(line[:300])
print('jobs with log files:', len(jobs))
print('labeled jobs without files:', len(set(labels) - set(jobs)))
print('jobs with files but no label:', len(set(jobs) - set(labels)))
by_label = collections.defaultdict(list)
for app, j in jobs.items():
    by_label[labels.get(app, {}).get('label')].append(j['lines'])
for l, v in by_label.items():
    v = sorted(v)
    print(f'{str(l):25s} jobs={len(v):3d} lines min/median/max = {v[0]}/{v[len(v)//2]}/{v[-1]}')"""),
    code("""# Example first error lines, two jobs per label
for l in by_label:
    print('=' * 20, l)
    shown = 0
    for app, j in jobs.items():
        if labels.get(app, {}).get('label') == l and j['first_errors']:
            print(app, dict(j['levels']))
            for e in j['first_errors']:
                print('   ', e[:200])
            shown += 1
            if shown == 2:
                break"""),
    md("## 3. Loghub issue #56 (Hadoop label caveat)"),
    code("""import requests
r = requests.get('https://api.github.com/repos/logpai/loghub/issues/56', timeout=20).json()
print(r.get('title')); print(r.get('state')); print(textwrap.fill(r.get('body') or '', 110))
for c in requests.get('https://api.github.com/repos/logpai/loghub/issues/56/comments', timeout=20).json():
    print('---', c['user']['login']); print(textwrap.fill(c['body'] or '', 110))"""),
    md("## 4. (Optional) Spark: are there real failure lines? (~10 min, 2.75 GiB)"),
    code("""RUN_SPARK = True
spark_counts, spark_examples = {}, {}
if RUN_SPARK:
    !wget -q "https://zenodo.org/records/8196385/files/Spark.tar.gz?download=1" -O Spark.tar.gz
    !mkdir -p spark && tar -xzf Spark.tar.gz -C spark
    markers = ['FetchFailed', 'Lost executor', 'ExecutorLostFailure', 'OutOfMemoryError',
               'exceeding memory limits', 'No space left on device', 'Connection refused',
               'Connection timed out', 'No route to host', 'RECEIVED SIGNAL', 'Resubmitting',
               'external shuffle', 'Failed to connect']
    for mk in markers:
        out = subprocess.run(['grep', '-rhF', mk, 'spark'], capture_output=True, text=True).stdout.splitlines()
        spark_counts[mk] = len(out)
        spark_examples[mk] = [o[:250] for o in out[:3]]
    for mk in markers:
        print(f'{mk:28s} {spark_counts[mk]}')"""),
    md("## 5. Save the summary"),
    code("""summary = {
    'hadoop': {
        'label_counts': {f'{w}|{l}': n for (w, l), n in counts.items()},
        'jobs_with_files': len(jobs),
        'labeled_without_files': sorted(set(labels) - set(jobs)),
        'unlabeled_with_files': sorted(set(jobs) - set(labels)),
        'lines_by_label': {str(l): sorted(v) for l, v in by_label.items()},
        'example_first_errors': {str(l): [e for app, j in jobs.items() if labels.get(app, {}).get('label') == l for e in j['first_errors']][:6] for l in by_label},
    },
    'issue_56': {'title': r.get('title'), 'state': r.get('state'), 'body': (r.get('body') or '')[:2000]},
    'spark': {'counts': spark_counts, 'examples': spark_examples},
}
json.dump(summary, open('data_summary.json', 'w'), indent=1)
from google.colab import files
files.download('data_summary.json')"""),
]
nbf.write(nb, "data_check.ipynb")
print("wrote data_check.ipynb")
