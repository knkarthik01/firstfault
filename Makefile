.PHONY: help install test demo gate charts paper arxiv fetch-loghub clean

help:
	@echo "make install       - editable install with dev tools + pre-commit hook"
	@echo "make test          - run tests"
	@echo "make demo          - local synthetic walkthrough; no model calls"
	@echo "make charts        - gate artifacts plus charts (requires charts extra)"
	@echo "make gate          - FirstFault gate checks (generator, baselines, oracle, cheat detector)"
	@echo "make paper         - paper tables, figures and PDF from runs/gate and ANALYSIS (needs charts extra, latexmk)"
	@echo "make arxiv         - arXiv source zip from the paper build"
	@echo "make fetch-loghub  - download Loghub Hadoop logs into data/raw (not committed)"
	@echo "make clean         - remove caches"

install:
	pip install -e ".[dev]"
	pre-commit install

test:
	python -m pytest -q

gate:
	python -m firstfault.gate --n-base 240 --seed 388 --out runs/gate/report.md --artifacts-dir runs/gate

demo:
	python -m firstfault.demo

charts: gate
	python -m firstfault.charts --source runs/gate --out runs/gate/charts

ANALYSIS ?=
paper: gate
	python -m firstfault.report_assets --gate runs/gate $(if $(ANALYSIS),--analysis $(ANALYSIS)) --out runs/report
	cd runs/report && latexmk -pdf -interaction=nonstopmode main.tex

arxiv: paper
	cd runs/report && rm -f ../firstfault-arxiv-source.zip && zip -r ../firstfault-arxiv-source.zip main.tex main.bbl neurips_2026.sty tables figures prompts

fetch-loghub:
	python scripts/fetch_loghub.py Hadoop

clean:
	find . -name "__pycache__" -type d -prune -exec rm -rf {} +
	rm -rf .pytest_cache *.egg-info build dist
