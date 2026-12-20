#!/usr/bin/env python3
"""Add source-checked institutional metadata to research records at no added service fee.

The script uses bibliographic metadata from OpenAlex. A missing match or network
failure is non-fatal: the Brief keeps the original paper link and never invents
an affiliation.
"""
from __future__ import annotations

import os
import json
from pathlib import Path
import re
import time
from datetime import datetime, timezone
from difflib import SequenceMatcher
from html.parser import HTMLParser
from urllib.parse import quote

import requests

OPENALEX = "https://api.openalex.org/works"
AFFILIATION_PARSER_VERSION = "arxiv-author-v5-latex-addr"


REVIEWED_AFFILIATIONS = json.loads((Path(__file__).resolve().parents[1] /
    "data/research/reviewed-affiliations.json").read_text(encoding="utf-8"))


def apply_reviewed_affiliations(paper):
    """Apply bibliographic evidence only to the exact reviewed paper version."""
    record = REVIEWED_AFFILIATIONS.get(paper.get("key"))
    if not record or record["pdf_url"] != paper.get("pdf_url"):
        return False
    if record["pdf_url"] != "https://arxiv.org/pdf/" + str(paper.get("arxiv_id", "")):
        return False
    paper["institutions"] = list(record["institutions"])
    if record.get("authors"):
        paper["authors"] = list(record["authors"])
    paper["affiliation_source_url"] = record["pdf_url"]
    return True


def _plain(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()


AFFILIATION_FIELDS = ('institutions', 'affiliation_source_url', 'affiliation_checked_at',
                      'affiliation_fallback_checked_at', 'affiliation_fallback_version',
                      'affiliation_manuscript_sha256')


def has_primary_affiliations(paper):
    """Recognise evidence tied to an immutable manuscript, not an index match."""
    version = str(paper.get('arxiv_id') or '')
    if not re.fullmatch(r'\d{4}\.\d{4,5}v\d+', version):
        return False
    primary = paper.get('affiliation_source_url') in {
        'https://arxiv.org/pdf/' + version, 'https://arxiv.org/html/' + version}
    verified = ((paper.get('full_text_status') == 'read' and paper.get('paper_text_sha256'))
                or paper.get('affiliation_manuscript_sha256')
                or paper.get('affiliation_fallback_version') == AFFILIATION_PARSER_VERSION)
    return bool(primary and verified and paper.get('institutions'))


def prefer_primary_affiliations(prior, incoming):
    """Keep a paper-derived byline when fresh discovery has only partial indexes."""
    result = dict(incoming)
    if apply_reviewed_affiliations(result):
        return result
    if (not has_primary_affiliations(prior) or has_primary_affiliations(incoming)
            or prior.get('key') != incoming.get('key')
            or prior.get('arxiv_id') != incoming.get('arxiv_id')
            or prior.get('pdf_url') != incoming.get('pdf_url')
            or (incoming.get('paper_text_sha256') and
                incoming['paper_text_sha256'] != prior.get('paper_text_sha256'))):
        return result
    for field in AFFILIATION_FIELDS:
        if field in prior:
            result[field] = prior[field]
        else:
            result.pop(field, None)
    if prior.get('full_text_status') == 'read' and prior.get('paper_text_sha256'):
        # Carry byline provenance through abstract-only discovery without
        # claiming that discovery itself has read the complete manuscript.
        result['affiliation_manuscript_sha256'] = prior['paper_text_sha256']
    return result


def _normal(value):
    return re.sub(r"[^a-z0-9]+", " ", _plain(value).casefold()).strip()


def clean_institutions(values, authors=()):
    """Keep institution names, excluding author-block links and footnote debris."""
    author_names = {_normal(author) for author in authors if _normal(author)}
    names = []
    seen = set()
    for value in values or []:
        name = re.split(r"\s*(?:E-?mail)\s*:", _plain(value), maxsplit=1, flags=re.I)[0].strip().rstrip(' .,:;')
        name = re.sub(r'^\\addr\s*', '', name, flags=re.I)
        name = re.sub(r"^The authors are with (?:the )?", "", name, flags=re.I)
        if re.match(r"^work (?:done|completed|performed) during (?:an? )?internship\b", name, re.I):
            continue
        # arXiv sometimes splits one affiliation into department, institution,
        # and city cells; a city must not be published as an institution.
        if re.fullmatch(r"[^,]+,\s*(?:Germany|USA|United States|UK|France|Canada|China)", name, re.I):
            continue
        if (re.fullmatch(r"[^,]+,\s*[^,]+,\s*Hong Kong", name, re.I)
                and not re.search(r"\b(?:university|institute|laboratory|lab|college|research)\b", name, re.I)):
            continue
        if re.fullmatch(r"Department of [^,]+", name, re.I):
            continue
        embedded = (re.search(r"\b((?:[A-Za-z]+ )*University of [^,()]+)", name, re.I)
                    if name.lower().startswith('department of ') else None)
        if embedded:
            name = embedded.group(1).strip().rstrip(' .,:;')
            name = re.sub(r",\s*(?:USA|United States|UK|Germany|France|Canada|China)$", "", name, flags=re.I)
        name = re.split(r"\s*\(work (?:done|completed|performed) during an internship\b|\s*correspondence to\s*:|\s*project page(?:\s*code)?\s*$", name, maxsplit=1, flags=re.I)[0].strip()
        people = [_normal(x) for x in re.split(r",|;|\s+and\s+", name, flags=re.I) if _normal(x)]
        if "footnotemark:" in name or (people and all(part in author_names for part in people)):
            continue
        # arXiv author blocks sometimes place contribution notes in affiliation cells.
        name = re.split(r"\s*(?:[,;]|\s*[∗*†‡])\s*[∗*†‡]?\s*(?:equal contribution|contributed equally)\b", name, maxsplit=1, flags=re.I)[0].strip()
        if re.fullmatch(r"\W*(?:equal contribution|contributed equally)\W*", name, flags=re.I):
            continue
        if re.search(r"^(?:this work|the work|the study) (?:is|was) (?:supported|funded)\b", name, re.I):
            continue
        postal = re.search(r",\s*(?:[A-Z]{2}\s+\d{5}(?:-\d{4})?|[A-Z]{1,2}\d[A-Z\d]?\s+\d[A-Z]{2})(?:,\s*[^,]+)?$", name)
        if postal:
            prefix = name[:postal.start()]
            if not re.search(r"\b(?:university|institute|school|college|academy|laboratory|lab|department|centre|center|research|ltd|inc)\b", prefix, re.I):
                continue
            name = prefix
        if (not name or len(name) >= 140
                or re.search(r"https?://|www\.|@|\b(?:project page|source code)\b", name, re.I)
                or re.search(r"^\d+[A-Z]|[a-z]\d+[A-Z]|\d+$", name)
                or _normal(name) in author_names):
            continue
        key = _normal(name)
        if key and key not in seen:
            names.append(name)
            seen.add(key)
    return names


def _request(url, *, params=None, contact=""):
    params = dict(params or {})
    key = _plain(os.environ.get("OPENALEX_API_KEY"))
    if key:
        params.setdefault("api_key", key)
    # The parameter is harmless for deployments where OpenAlex ignores it and
    # still identifies the project on older-compatible endpoints.
    if contact:
        params.setdefault("mailto", contact)
    headers = {
        "User-Agent": "AIEO-Brief/3.2 (research metadata; https://brief.hamelberg-ai.com)"
    }
    response = requests.get(url, params=params, headers=headers, timeout=30)
    response.raise_for_status()
    return response.json()


def _verify_source(url):
    """Return True only after the original HTTPS paper URL responds."""
    url = _plain(url)
    if not url.startswith("https://"):
        return False
    headers = {"User-Agent": "AIEO-Brief/3.2 (source-link check; https://brief.hamelberg-ai.com)"}
    try:
        response = requests.head(url, headers=headers, allow_redirects=True, timeout=15)
        if response.status_code in (403, 405) or response.status_code >= 500:
            response = requests.get(url, headers=headers, allow_redirects=True, timeout=20, stream=True)
        return 200 <= response.status_code < 400 and response.url.startswith("https://")
    except requests.RequestException:
        return False


def _candidate_score(paper, work):
    expected = _normal(paper.get("original_headline"))
    actual = _normal(work.get("display_name") or work.get("title"))
    if not expected or not actual:
        return 0.0
    score = SequenceMatcher(None, expected, actual).ratio()
    ids = work.get("ids") or {}
    arxiv = re.sub(r"v\d+$", "", _plain(paper.get("arxiv_id")), flags=re.I)
    if arxiv and any(arxiv in _plain(value) for value in ids.values()):
        score += 1.0
    doi = _plain(paper.get("doi")).casefold()
    if doi and doi in _plain(ids.get("doi")).casefold():
        score += 1.0
    if _plain(paper.get("date")) == _plain(work.get("publication_date")):
        score += 0.1
    return score


def _lookup(paper, contact=""):
    doi = _plain(paper.get("doi"))
    if doi:
        try:
            work = _request(
                f"{OPENALEX}/https://doi.org/{quote(doi, safe='/')}",
                contact=contact,
            )
            return work if _candidate_score(paper, work) >= 0.8 else None
        except requests.RequestException:
            pass
    data = _request(
        OPENALEX,
        params={
            "search": _plain(paper.get("original_headline")),
            "per_page": 5,
            "select": "id,display_name,publication_date,ids,authorships",
        },
        contact=contact,
    )
    candidates = data.get("results") or []
    if not candidates:
        return None
    best = max(candidates, key=lambda work: _candidate_score(paper, work))
    return best if _candidate_score(paper, best) >= 0.88 else None


def _institutions(work):
    names = []
    for authorship in work.get("authorships") or []:
        for institution in authorship.get("institutions") or []:
            name = _plain(institution.get("display_name"))
            if name and name.casefold() not in {item.casefold() for item in names}:
                names.append(name)
    return clean_institutions(names)


class _ArxivAuthorInstitutions(HTMLParser):
    """Read affiliation cells in arXiv's author block, never the repository name."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth = 0
        self.parts = []
        self.affiliation_depth = 0
        self.label_depth = 0
        self.affiliation_parts = []
        self.affiliations = []

    def handle_starttag(self, tag, attrs):
        classes = dict(attrs).get("class", "").split()
        if tag == "div" and "ltx_authors" in classes and not self.depth:
            self.depth = 1
        elif self.depth:
            if tag == "div":
                self.depth += 1
            if tag == "span" and "ltx_role_affiliation" in classes:
                self.affiliation_depth = 1
                self.affiliation_parts = []
            elif tag == "span" and self.affiliation_depth:
                self.affiliation_depth += 1
                if "ltx_contact_name" in classes:
                    self.label_depth = self.affiliation_depth

    def handle_endtag(self, tag):
        if tag == "span" and self.affiliation_depth:
            if self.label_depth == self.affiliation_depth:
                self.label_depth = 0
            self.affiliation_depth -= 1
            if not self.affiliation_depth:
                value = _plain(" ".join(self.affiliation_parts))
                if value:
                    self.affiliations.append(value)
        if self.depth and tag == "div":
            self.depth -= 1

    def handle_data(self, data):
        if self.depth:
            value = _plain(data)
            if value:
                self.parts.append(value)
                if self.affiliation_depth and not self.label_depth:
                    self.affiliation_parts.append(value)


def _arxiv_institutions(paper):
    aid = _plain(paper.get("arxiv_id"))
    if not re.fullmatch(r"\d{4}\.\d{4,5}(?:v\d+)?", aid):
        return [], ""
    url = f"https://arxiv.org/html/{aid}"
    response = requests.get(url, timeout=30, headers={"User-Agent": "AIEO-Brief/3.2 (author affiliation check; https://brief.hamelberg-ai.com)"})
    response.raise_for_status()
    parser = _ArxivAuthorInstitutions()
    parser.feed(response.text)
    author_block = _normal(" ".join(parser.parts))
    if not any(_normal(author) in author_block for author in paper.get("authors") or [] if _normal(author)):
        return [], ""
    # Superscript affiliation numbers can share one span with several
    # institutions, including companies without an academic keyword.
    numbered = [part.strip() for value in parser.affiliations
                for part in re.split(r"(?:^|[,\s]+)\d+\s*(?=[A-Za-z])", value)
                if part.strip()]
    names = clean_institutions(numbered, paper.get("authors"))
    author_names = {_normal(author) for author in paper.get("authors") or []}
    # In unmarked blocks the last author's superscript is followed directly
    # by affiliation 1. Do not treat intervening author names as institutions.
    affiliation_start = next((index for index, part in enumerate(parser.parts)
        if index and part == "1" and
        re.fullmatch(r"\d+(?:\s*,\s*\d+)*", parser.parts[index - 1])), len(parser.parts))
    for index, part in enumerate(parser.parts[:-1]):
        candidate = parser.parts[index + 1].strip().rstrip(',')
        if (index >= affiliation_start and re.fullmatch(r"\d+(?:\s*,\s*\d+)*", part)
                and _normal(candidate) not in author_names
                and re.search(r"[A-Za-z]", candidate)):
            names.extend(clean_institutions([candidate], paper.get("authors")))
            names = clean_institutions(names, paper.get("authors"))
    for part in parser.parts:
        if (re.search(r"\b(university|université|universidad|institute|college|academy)\b", part, re.I)
                and part not in names):
            names.extend(clean_institutions([part], paper.get("authors")))
            names = clean_institutions(names, paper.get("authors"))
    return names, url if names else ""


def numbered_pdf_affiliations(text):
    """Extract explicitly numbered affiliations from an already-read paper."""
    appendix = re.search(r"^\s*AFFILIATIONS\s*\n((?:[ \t]*\d{1,3}\.[ \t]+[^\n]+\n?)+)", text, re.I | re.M)
    if appendix:
        pairs = re.findall(r"^[ \t]*(\d+)\.[ \t]+(.+)$", appendix[1], re.M)
        if [int(n) for n, _ in pairs] == list(range(1, len(pairs) + 1)):
            return clean_institutions([name for _, name in pairs])
    front = re.split(r"\babstract\b", text[:2400], maxsplit=1, flags=re.I)[0]
    pairs = []
    for line in front.splitlines():
        if not re.match(r"^\s*\d{1,2}\s*[A-Z]", line):
            if pairs:
                break
            continue
        found = re.findall(r"(?:^|\s)(\d{1,2})\s*([A-Z].*?)(?=\s+\d{1,2}\s*[A-Z]|$)", line.strip())
        if not pairs and found and found[0][0] != "1":
            continue
        pairs.extend(found)
    if len(pairs) >= 2 and [int(n) for n, _ in pairs] == list(range(1, len(pairs)+1)):
        names = [name for _, name in pairs]
        if any(re.search(r"university|institute|college|academy|laborator", name, re.I)
               or re.fullmatch(r"[A-Z]{3,}", name) for name in names):
            return clean_institutions(names)
    return []


def _age_days(value, now):
    value = _plain(value)
    if not value:
        return None
    try:
        return (now - datetime.fromisoformat(value.replace("Z", "+00:00"))).days
    except ValueError:
        return None


def enrich_affiliations(papers, *, contact="", refresh_days=30):
    """Mutate paper records with checked source and institutional metadata."""
    now = datetime.now(timezone.utc)
    verified_at = now.isoformat()
    status = []
    for paper in papers:
        paper["institutions"] = clean_institutions(paper.get("institutions"), paper.get("authors"))
        source_age = _age_days(paper.get("source_verified_at"), now)
        source_ok = source_age is not None and source_age < refresh_days
        if not source_ok and _verify_source(paper.get("url")):
            paper["source_verified_at"] = verified_at
            source_ok = True

        if apply_reviewed_affiliations(paper):
            status.append({"key": paper.get("key"), "status": "source_reviewed",
                           "source_verified": source_ok, "institutions": len(paper["institutions"])})
            continue

        affiliation_age = _age_days(paper.get("affiliation_checked_at"), now)
        if has_primary_affiliations(paper):
            status.append({"key": paper.get("key"), "status": "primary_paper",
                           "source_verified": source_ok, "institutions": len(paper["institutions"])})
            continue
        fallback_age = _age_days(paper.get("affiliation_fallback_checked_at"), now)
        old_html_parser = (str(paper.get("affiliation_source_url", "")).startswith("https://arxiv.org/html/")
                           and paper.get("affiliation_fallback_version") != AFFILIATION_PARSER_VERSION)
        if (not old_html_parser and affiliation_age is not None and affiliation_age < refresh_days
                and (paper["institutions"] or not paper.get("arxiv_id")
                     or (fallback_age is not None and fallback_age < refresh_days
                         and paper.get("affiliation_fallback_version") == AFFILIATION_PARSER_VERSION))):
            status.append({
                "key": paper.get("key"),
                "status": "cached",
                "source_verified": source_ok,
                "institutions": len(paper["institutions"]),
            })
            continue
        try:
            work = _lookup(paper, contact=contact)
            paper["affiliation_checked_at"] = verified_at
            if work:
                names = _institutions(work)
                if names:
                    paper["institutions"] = names
                work_id = _plain(work.get("id"))
                if work_id and names:
                    paper["affiliation_source_url"] = "https://openalex.org/" + work_id.rsplit("/", 1)[-1]
                result = "matched"
            else:
                result = "not_matched"
            if (not paper["institutions"] or paper.get("affiliation_source_url", "").startswith("https://arxiv.org/html/")) and paper.get("arxiv_id"):
                names, url = _arxiv_institutions(paper)
                paper["affiliation_fallback_checked_at"] = verified_at
                paper["affiliation_fallback_version"] = AFFILIATION_PARSER_VERSION
                if names or old_html_parser:
                    paper["institutions"] = names
                    paper["affiliation_source_url"] = url
                    result = "arxiv_authors" if names else "not_matched"
            status.append({
                "key": paper.get("key"),
                "status": result,
                "source_verified": source_ok,
                "institutions": len(paper["institutions"]),
            })
        except (requests.RequestException, ValueError, TypeError):
            try:
                names, url = _arxiv_institutions(paper)
                paper["affiliation_fallback_checked_at"] = verified_at
                paper["affiliation_fallback_version"] = AFFILIATION_PARSER_VERSION
                if names:
                    paper["institutions"] = names
                    paper["affiliation_source_url"] = url
                    paper["affiliation_checked_at"] = verified_at
                    status.append({
                        "key": paper.get("key"), "status": "arxiv_authors",
                        "source_verified": source_ok, "institutions": len(names),
                    })
                    continue
            except requests.RequestException:
                pass
            status.append({
                "key": paper.get("key"),
                "status": "unavailable",
                "source_verified": source_ok,
                "institutions": len(paper["institutions"]),
            })
        time.sleep(0.12)
    return status
