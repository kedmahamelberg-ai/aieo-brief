"""Fetch hash-bound public copies when a publisher URL exposes only a template."""
import hashlib
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

SELECTORS = {
    'www.mfa.gov.cn': '#News_Body_Txt_A',
    'www.ecnu.edu.cn': '.v_news_content',
    'finance.eastmoney.com': '#ContentBody',
    'm.sohu.com': '.article-content',
}


def verified_text(supplement, get=requests.get):
    if supplement.get('evidence_text'):
        return supplement['evidence_text']
    url = supplement.get('source_url', '')
    host = urlparse(url).hostname
    if not url.startswith('https://') or host not in SELECTORS:
        return ''
    try:
        response = get(url, timeout=30)
        response.raise_for_status()
        soup = BeautifulSoup(response.content, 'html.parser')
        article = soup.select_one(SELECTORS[host])
        if article is None:
            return ''
        for node in article.select('style,script,nav,aside,.surplus-btn'):
            node.decompose()
        text = '\n'.join(' '.join(line.split()) for line in article.get_text('\n').splitlines() if line.strip())
        if host == 'www.mfa.gov.cn':
            # Bind the complete exchange to its reviewed hash, excluding
            # unrelated questions in the same press conference.
            paras = [p.get_text(strip=True) for p in article.select('p')]
            starts = [i for i, p in enumerate(paras)
                      if '记者：' in p and '陈杰' in p and '人工智能合作组织' in p]
            if len(starts) != 1:
                return ''
            start = starts[0]
            stop = next((i for i in range(start + 1, len(paras))
                         if '记者：' in paras[i]), len(paras))
            text = '\n'.join(p for p in paras[start:stop] if p)
        if hashlib.sha256(text.encode()).hexdigest() != supplement.get('evidence_sha256'):
            return ''
        return text
    except (requests.RequestException, ValueError):
        return ''


def reviewed_un_intro(sources, seed, published, fingerprints, get=requests.get):
    """Match Observatory #70 for an older, already stored UN News body."""
    from source_evidence_quality import assess_body

    review = seed.get('reviewed_un_intro')
    if not review or len(published) != 1 or len(sources) > 1:
        return sources
    record = published[0]
    url = record.get('url', '')
    if (url != review['source_url'] or not url.startswith('https://news.un.org/zh/story/')
            or fingerprints.get(record.get('article_id')) != review['original_sha256']):
        return sources
    if sources and (sources[0]['source_url'] != url
                    or sources[0]['quality']['body_sha256'] != review['original_sha256']):
        return sources
    try:
        response = get(url, timeout=20, allow_redirects=False)
        if response.status_code != 200:
            return sources
        page = BeautifulSoup(response.content, 'html.parser', from_encoding='utf-8')
    except requests.RequestException:
        return sources
    heads = page.select('main#content h1')
    leads = page.select('main#content #block-views-block-content-fields-block-lead .views-field-field-news-story-lead')
    bodies = page.select('main#content #block-views-block-content-fields-block-body')
    if not (len(heads) == len(leads) == len(bodies) == 1):
        return sources
    # The private snapshot can have advanced ahead of the published edition.
    # Reproduce the old release digest independently before adding the lead.
    title = heads[0].get_text(strip=True)
    body = '\n\n'.join(' '.join(x.get_text().split()) for x in bodies[0].select('p,h4'))
    previous = title + '\n\n' + body
    if (not body or ''.join(bodies[0].get_text().split()) != ''.join(body.split())
            or hashlib.sha256(previous.encode()).hexdigest() != review['original_sha256']):
        return sources
    lead = ' '.join(leads[0].get_text(' ', strip=True).split())
    restored = '\n\n'.join((title, lead, body))
    quality = assess_body({'body_text': restored, 'content_basis': 'full_source'})
    if not quality['usable_complete_body'] or [quality['body_sha256']] != seed.get('evidence_sha256'):
        return sources
    source = sources[0] if sources else {
        'source_number': 1, 'source_url': url, 'publisher': record['publisher'],
        'headline': record['headline'], 'published_at': record.get('published_date', ''),
    }
    return [{**source, 'evidence': restored, 'quality': quality, 'evidence_basis': 'verified_copy'}]
