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
