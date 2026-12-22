#!/usr/bin/env python3
"""Fail a research run when an accessible full paper remains a title-only page.

This check reads only original paper files. It never dispatches a model or
turns an unverified draft into public copy.
"""
import json
import os
from pathlib import Path
from research_reading import complete_research_article, read_paper

ROOT = Path(__file__).resolve().parents[1]


def source_ready_stubs(papers, reader=read_paper):
    failures = []
    for paper in papers:
        if complete_research_article(paper) or not (paper.get('arxiv_id') or paper.get('pdf_url') or paper.get('source') == 'pnas'):
            continue
        reading = reader(paper)
        if reading.get('status') == 'read':
            failures.append({'key': paper['key'], 'source': reading['url']})
    return failures


def main():
    papers = json.loads((ROOT / 'data/research/public.json').read_text())['papers']
    # The collector already tested held papers in this checkout. Only skip
    # identical inaccessible records. New or reopened papers still get audited.
    inputs = ROOT / 'data/research/private/inputs.json'
    probes = json.loads(inputs.read_text())['papers'] if os.getenv('GITHUB_ACTIONS') == 'true' and inputs.exists() else []
    unavailable = {(p['key'],p.get('metadata_sha256'),p.get('pdf_url')) for p in probes
                   if p.get('full_text_probe') and p['full_text_probe'] != 'read'}
    failures = source_ready_stubs(p for p in papers
                                  if (p['key'],p.get('metadata_sha256'),p.get('pdf_url')) not in unavailable)
    for item in failures:
        print(f"::error::Full original paper is accessible, but {item['key']} remains a title-only page: {item['source']}")
    if failures:
        raise SystemExit(1)
    print('No accessible full-paper research stubs found.')


if __name__ == '__main__':
    main()
