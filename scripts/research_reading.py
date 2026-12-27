"""Private, version-bound reading of complete extractable paper text."""
import hashlib
import json
from functools import lru_cache
from pathlib import Path
from editorial_corrections import PNAS_READINGS
import io
import re
import unicodedata
import xml.etree.ElementTree as ET
from difflib import SequenceMatcher
from datetime import date
from urllib.parse import unquote, urlparse
import requests

READING_VERSION = 'paper-practitioner-v1'
PDF_READER_VERSION = 2
HTML_READER_VERSION = 1
PMC_READER_VERSION = 1
# Exact author manuscripts verified against the journal title and author list.
PNAS_ARXIV_MANUSCRIPTS = {
    '10.1073/pnas.2610670123': '2611.00380v1',
    '10.1073/pnas.2609978123': '2602.00333v1',
    '10.1073/pnas.2612349123': '2603.14728v1',
}
# Exact publisher PDFs in the NIH open collection. A host alone is never proof.
PNAS_PMC_PDFS = {
    '10.1073/pnas.2638566123': (
        'https://pmc-oa-opendata.s3.amazonaws.com/PMC13875323.1/PMC13875323.1.pdf',
        '1aeb8b0e1310900315073231d2fd4fa59338015e61b1a88f71146fdd894599b1',
    ),
}
MAX_PDF_BYTES = 64 * 1024 * 1024
MAX_HTML_BYTES = 8 * 1024 * 1024
MAX_PAPER_CHARS = 600000
# The arXiv abstract and manuscript use different titles for this verified ID.
# Keep aliases exact and ID-bound so a different paper still fails identity review.
ARXIV_MANUSCRIPT_TITLE_ALIASES = {
    '2611.33158': {
        'one policy one million manipulators',
        'omniact one policy one million manipulators',
    },
}



@lru_cache(maxsize=1)
def reviewed_journal_records():
    path = Path(__file__).resolve().parents[1] / PNAS_READINGS
    return {entry['key']: entry for entry in json.loads(path.read_text())['research']}


def verified_pnas_html(row):
    """Match only the reviewed journal version, never a publisher abstract or preprint."""
    audit = reviewed_journal_records().get(row.get('key'))
    if not audit:
        return False
    doi = row.get('doi', '')
    return (row.get('source') == 'pnas' and not row.get('arxiv_id')
            and row.get('original_headline') == audit['original_headline']
            and row.get('metadata_sha256') == audit['reviewed_metadata_sha256']
            and row.get('paper_doi') == doi and row.get('url') == 'https://doi.org/' + doi
            and row.get('paper_source_url') == 'https://www.pnas.org/doi/full/' + doi
            and [row['paper_source_url']] == audit['source_urls']
            and all(row.get(field) == audit['after'][field] for field in
                    ('paper_doi', 'paper_sections', 'paper_text_sha256', 'paper_format')))


def verified_paper_reading(row):
    """A stored full-paper label needs the completed reading's source proof."""
    if (row.get('summary_basis') != 'Summary of the paper'
            or row.get('full_text_status') != 'read'
            or not re.fullmatch(r'[0-9a-f]{64}', row.get('paper_text_sha256') or '')):
        return False
    if row.get('paper_format') == 'pnas_html':
        return verified_pnas_html(row)
    return ((type(row.get('paper_pages')) is int and row['paper_pages'] >= 1)
                 or (type(row.get('paper_sections')) is int and row['paper_sections'] >= 2
                     and row.get('paper_source_url') == 'https://arxiv.org/html/' + str(row.get('arxiv_id', ''))
                     and (not str(row.get('doi', '')).startswith('10.1073/pnas.')
                          or PNAS_ARXIV_MANUSCRIPTS.get(str(row.get('doi', '')).lower()) == row.get('arxiv_id'))
                     and bool(re.fullmatch(r'\d{4}\.\d{4,5}(?:v\d+)?', str(row.get('arxiv_id', '')))))
                 or (type(row.get('paper_sections')) is int and row['paper_sections'] >= 2
                     and bool(re.fullmatch(r'PMC\d+', str(row.get('paper_pmcid', ''))))
                     and row.get('paper_source_url') == 'https://www.ebi.ac.uk/europepmc/webservices/rest/' + str(row.get('paper_pmcid', '')) + '/fullTextXML'
                     and row.get('paper_doi') == row.get('doi')
                     and bool(re.fullmatch(r'10\.1073/pnas\.\d+', str(row.get('doi', ''))))))


def complete_research_article(row):
    """Match the publication gate and require actual body copy."""
    body = row.get('body_paragraphs')
    return bool(row.get('has_editorial') and isinstance(body, list)
                and any(isinstance(p, str) and p.strip() for p in body)
                and verified_paper_reading(row))


def ready_for_research_feed(row):
    """Only publish a complete, verified reading with all reader-facing sections."""
    return (complete_research_article(row) and row.get('evidence_scope') == 'paper_text'
            and all(isinstance(row.get(k), str) and row[k].strip()
                    for k in ('headline', 'deck', 'what_happened', 'why_it_matters', 'limitation')))


def restore_reading_scope(row):
    """Repair a collector-scope overwrite only when full-paper proof survives."""
    if row.get('evidence_scope') != 'paper_text' and verified_paper_reading(row):
        return {**row, 'evidence_scope': 'paper_text'}
    return row


def withhold_abstract_summary(row):
    """Remove editorial copy unless a complete paper reading is cryptographically proven."""
    if not verified_paper_reading(row):
        return {**row,
                'has_editorial': False,
                'headline': row.get('original_headline') or row.get('headline', ''),
                'deck': 'A checked summary requires reading the full paper. Open the paper for its source and access options.',
                'what_happened': '',
                'why_it_matters': '',
                'body_paragraphs': [],
                'limitation': '',
                'summary_basis': 'Original paper title',
                'reading_minutes': 1,
                'summary_status': 'full_text_required'}
    return row


def needs_upgrade(row):
    return (not row.get('has_editorial') or bool(style_problem(row)) or row.get('research_reading_version') != READING_VERSION
            or (row.get('evidence_scope') != 'paper_text' and row.get('pdf_reader_version', 1) < PDF_READER_VERSION
                and row.get('full_text_status') in ('pdf_size_limit', 'pdf_text_unreadable'))
            or (row.get('evidence_scope') != 'paper_text' and row.get('arxiv_id')
                and row.get('html_reader_version', 0) < HTML_READER_VERSION
                and row.get('full_text_status') in ('pdf_size_limit', 'pdf_text_unreadable', 'pdf_unavailable', 'incomplete_text_extraction', 'paper_reading_size'))
            or (row.get('evidence_scope') != 'paper_text'
                and str(row.get('arxiv_id', '')).split('v')[0] in ARXIV_MANUSCRIPT_TITLE_ALIASES
                and row.get('full_text_status') == 'paper_identity_mismatch')
            or (row.get('evidence_scope') != 'paper_text' and str(row.get('doi', '')).startswith('10.1073/pnas.')
                and row.get('pmc_reader_version', 0) < PMC_READER_VERSION)
            or (row.get('evidence_scope') != 'paper_text' and row.get('full_text_retry_after', '9999') <= date.today().isoformat()))


def waiting_for_full_text(paper,prior):
    # A withheld paper is not a new job on every hourly wake-up. A new
    # manuscript, locator or reader can still be assessed immediately.
    # A probe affects scheduling only. The writer must still read and validate
    # the complete original independently before any summary is accepted.
    if paper.get('full_text_probe') == 'read':
        return False
    if prior.get('has_editorial') or prior.get('full_text_status')!='pdf_unavailable':
        return False
    if not prior.get('metadata_sha256') or any((paper.get(k) or '')!=(prior.get(k) or '')
            for k in ('metadata_sha256','doi','arxiv_id','pdf_url','url')):
        return False
    if any(prior.get(k,version)!=version for k,version in (
            ('pdf_reader_version',PDF_READER_VERSION),('html_reader_version',HTML_READER_VERSION),
            ('pmc_reader_version',PMC_READER_VERSION if paper.get('source')=='pnas' else 0))):
        return False
    try:
        return date.today()<date.fromisoformat(prior.get('full_text_retry_after',''))
    except (ValueError,TypeError):
        return False


def allowed_pdf(url):
    host = (urlparse(url).hostname or '').lower()
    return url.startswith('https://') and any(host == d or host.endswith('.' + d) for d in ('arxiv.org', 'pnas.org', 'ssrn.com'))


def publisher_pdf_urls(doi, links):
    """Accept Crossref's publisher PDF even when it labels its type unspecified."""
    urls = []
    for link in links or []:
        url = link.get('URL', '')
        if not allowed_pdf(url):
            continue
        path = unquote(urlparse(url).path).lower()
        official_pnas = (doi.lower().startswith('10.1073/pnas.') and
                         (urlparse(url).hostname or '').lower() in ('pnas.org', 'www.pnas.org') and
                         path == '/doi/pdf/' + doi.lower())
        if link.get('content-type') == 'application/pdf' or official_pnas:
            if url not in urls:
                urls.append(url)
    return urls


def checked_pdf_unicode(pages, pdf_hash):
    """Repair only visually verified broken font mappings. Never drop glyphs."""
    # RUA-R1 v1, Figure 1 on page 2. CambriaMath maps both tau and A to
    # a lone high surrogate. Bind the transcription to bytes and exact context.
    if pdf_hash == '8f2a10e32e39cb53c369fd96137c1d2a2c78d05879715ddcc5839f556e8a44b7' and len(pages) == 45:
        broken = 'Credit Assignment\n\ud8351 \ud8351\n\ud8352 \ud8352\n\ud8353 \ud8353\nTwo-Stage Curriculum'
        if pages[1].count(broken) == 1:
            pages[1] = pages[1].replace(broken, 'Credit Assignment\nτ1 A1\nτ2 A2\nτ3 A3\nTwo-Stage Curriculum')
    if any(re.search(r'[\ud800-\udfff]', page) for page in pages):
        raise ValueError('pdf_invalid_unicode')


def verified_pdf_title(title, digest):
    # The v1 arXiv record adds a project name absent from the printed title.
    # Do not strip arbitrary prefixes or accept another version of this PDF.
    printed = 'Evolving Procedural Memory from User Traffic for Agentic Graphic Design'
    if (title == 'Designer-RSI: ' + printed and
            digest == '8c4451a78d690135d431282505bbfc40f6e9f0934fec89c4af598c061fcb71d0'):
        return printed
    return title


def extract_paper(content, title):
    from pypdf import PdfReader
    if not content.startswith(b'%PDF-'):
        raise ValueError('not_pdf')
    reader = PdfReader(io.BytesIO(content))
    if reader.is_encrypted or not 2 <= len(reader.pages) <= 200:
        raise ValueError('unsupported_pdf')
    pages = [re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', unicodedata.normalize('NFKC', p.extract_text() or '')) for p in reader.pages]
    checked_pdf_unicode(pages, hashlib.sha256(content).hexdigest())
    def title_words(value):
        value = value.replace(r'\ell', 'ℓ').replace(r'\infty', '∞').replace('_', '')
        return re.findall(r'\w+|∞', unicodedata.normalize('NFKC', value).casefold())

    expected = title_words(verified_pdf_title(title, hashlib.sha256(content).hexdigest()))
    actual = title_words(pages[0][:500])
    exact = ''.join(expected) in ''.join(actual)
    # Publisher metadata sometimes omits a year or article in the PDF title.
    # Permit only a few inserted words, never substitutions or missing title words.
    near = False
    if not exact and len(expected) >= 8:
        for start in range(min(len(actual), 30)):
            if actual[start] != expected[0]:
                continue
            pos = start; extras = 0
            for word in expected[1:]:
                pos += 1
                while pos < len(actual) and actual[pos] != word and extras < 3:
                    pos += 1; extras += 1
                if pos >= len(actual) or actual[pos] != word:
                    break
            else:
                near = True
                break
    if not (exact or near):
        raise ValueError('paper_identity_mismatch')
    # A figure or formula page can have little selectable text without making
    # the surrounding, fully extracted paper an abstract-only reading.
    sparse_pages = sum(len(re.sub(r'\s+', '', p)) < 80 for p in pages)
    if sparse_pages > (1 if len(pages) >= 10 else 0):
        raise ValueError('incomplete_text_extraction')
    text = '\n\n'.join('[PDF page %d]\n%s' % (i + 1, p) for i, p in enumerate(pages))
    if len(text) < 2500 or len(text) > MAX_PAPER_CHARS:
        raise ValueError('paper_reading_size')
    return {'text': text, 'pages': len(pages), 'pdf_sha256': hashlib.sha256(content).hexdigest(),
            'text_sha256': hashlib.sha256(text.encode()).hexdigest()}


def extract_arxiv_html(content, title, arxiv_id=''):
    """Read the complete arXiv article, excluding the site's surrounding UI."""
    from bs4 import BeautifulSoup
    if b'</article>' not in content.lower():
        raise ValueError('incomplete_html_article')
    soup = BeautifulSoup(content, 'html.parser')
    article = soup.select_one('article.ltx_document')
    heading = article.select_one('h1.ltx_title_document') if article else None
    if not heading:
        raise ValueError('html_article_missing')
    words = lambda value: re.findall(r'\w+', unicodedata.normalize('NFKC', value).casefold())
    for line_break in heading.find_all('br'):
        line_break.replace_with(' ')
    actual = words(heading.get_text('', strip=False))
    expected = words(title)
    # arXiv's converter sometimes replaces one title letter with an image.
    # Permit exactly one missing character in one word, with every other word exact.
    one_missing_letter = (len(actual) == len(expected) and len(expected) >= 5
                          and sum(a != b for a, b in zip(actual, expected)) == 1
                          and any(len(b) == len(a) + 1 and any(b[:i] + b[i+1:] == a for i in range(len(b)))
                                  for a, b in zip(actual, expected) if a != b))
    # The exact arXiv version can contain a transposed pair in its HTML title
    # (TorchCruves versus the metadata's TorchCurves). Permit one adjacent
    # transposition in one word, with all other title words unchanged.
    one_transposition = (len(actual) == len(expected) and len(expected) >= 2
                         and sum(a != b for a, b in zip(actual, expected)) == 1
                         and any(len(a) == len(b) and len(b) >= 6
                                 and any(a == b[:i] + b[i+1] + b[i] + b[i+2:]
                                         for i in range(len(b)-1))
                                 for a, b in zip(actual, expected) if a != b))
    manuscript_title = ' '.join(actual)
    verified_alias = (str(arxiv_id).split('v')[0] in ARXIV_MANUSCRIPT_TITLE_ALIASES
                      and manuscript_title in ARXIV_MANUSCRIPT_TITLE_ALIASES[str(arxiv_id).split('v')[0]]
                      and ' '.join(expected) == 'omniact one policy one million embodiments')
    if actual != expected and not one_missing_letter and not one_transposition and not verified_alias:
        raise ValueError('paper_identity_mismatch')
    sections = article.find_all('section', recursive=False)
    if len(sections) < 2 or not article.select_one('.ltx_abstract'):
        raise ValueError('incomplete_html_article')
    for element in article.select('script, style'):
        element.decompose()
    text = '\n\n'.join(element.get_text(' ', strip=True) for element in article.children
                       if getattr(element, 'name', None) and element.get_text(' ', strip=True))
    text = unicodedata.normalize('NFKC', text)
    if not 2500 <= len(text) <= MAX_PAPER_CHARS:
        raise ValueError('paper_reading_size')
    return {'text': text, 'sections': len(sections), 'html_sha256': hashlib.sha256(content).hexdigest(),
            'text_sha256': hashlib.sha256(text.encode()).hexdigest()}


def read_arxiv_html(paper):
    arxiv_id = str(paper.get('arxiv_id') or '')
    if not re.fullmatch(r'\d{4}\.\d{4,5}(?:v\d+)?', arxiv_id):
        return {'status': 'html_unavailable'}
    url = 'https://arxiv.org/html/' + arxiv_id
    try:
        with requests.get(url, stream=True, allow_redirects=False, timeout=45,
                          headers={'User-Agent': 'AIEO-Brief (paper reading; https://brief.hamelberg-ai.com)'}) as response:
            if response.status_code != 200 or 'text/html' not in response.headers.get('Content-Type', '').lower():
                return {'status': 'html_unavailable'}
            parts = []; size = 0
            for chunk in response.iter_content(65536):
                size += len(chunk)
                if size > MAX_HTML_BYTES:
                    return {'status': 'html_size_limit'}
                parts.append(chunk)
        return {**extract_arxiv_html(b''.join(parts), paper['original_headline'], arxiv_id),
                'status': 'read', 'url': url, 'format': 'arxiv_html'}
    except requests.RequestException:
        return {'status': 'html_unavailable'}
    except ValueError as error:
        return {'status': str(error) if str(error) in ('html_article_missing', 'incomplete_html_article',
                                                     'paper_identity_mismatch', 'paper_reading_size') else 'html_text_unreadable'}


def read_pmc_xml(paper):
    """Fetch a DOI-matched complete article from Europe PMC when PNAS blocks PDF access."""
    doi = str(paper.get('doi') or '').lower()
    if not re.fullmatch(r'10\.1073/pnas\.\d+', doi):
        return {'status': 'pmc_unavailable'}
    api = 'https://www.ebi.ac.uk/europepmc/webservices/rest/'
    try:
        search = requests.get(api + 'search', params={'query': 'DOI:' + doi, 'format': 'json', 'pageSize': 10},
                              timeout=45, headers={'User-Agent': 'AIEO-Brief (paper reading; https://brief.hamelberg-ai.com)'})
        search.raise_for_status()
        matches = search.json().get('resultList', {}).get('result', [])
        pmcid = next((str(item.get('pmcid')) for item in matches
                      if str(item.get('doi', '')).lower() == doi
                      and item.get('isOpenAccess') == 'Y'
                      and re.fullmatch(r'PMC\d+', str(item.get('pmcid', '')))), '')
        if not pmcid:
            return {'status': 'pmc_unavailable'}
        url = api + pmcid + '/fullTextXML'
        with requests.get(url, stream=True, timeout=45,
                          headers={'User-Agent': 'AIEO-Brief (paper reading; https://brief.hamelberg-ai.com)'}) as response:
            response.raise_for_status()
            parts = []; size = 0
            for chunk in response.iter_content(65536):
                size += len(chunk)
                if size > MAX_HTML_BYTES:
                    return {'status': 'pmc_size_limit'}
                parts.append(chunk)
        content = b''.join(parts)
        root = ET.fromstring(content)
        meta = root.find('.//{*}article-meta')
        if meta is None:
            return {'status': 'pmc_text_unreadable'}
        source_dois = [str(node.text or '').strip().lower() for node in meta.findall('{*}article-id')
                       if node.get('pub-id-type') == 'doi']
        if doi not in source_dois:
            return {'status': 'paper_identity_mismatch'}
        title_node = meta.find('{*}title-group/{*}article-title')
        source_title = ' '.join(title_node.itertext()) if title_node is not None else ''
        normalize = lambda value: ' '.join(re.findall(r'\w+', unicodedata.normalize('NFKC', value).casefold()))
        if SequenceMatcher(None, normalize(source_title), normalize(paper['original_headline'])).ratio() < .9:
            return {'status': 'paper_identity_mismatch'}
        body = root.find('{*}body')
        sections = len(body.findall('.//{*}sec')) if body is not None else 0
        if sections < 2:
            return {'status': 'incomplete_xml_article'}
        abstract = meta.find('{*}abstract')
        text = (' '.join(abstract.itertext()) + '\n\n' if abstract is not None else '') + ' '.join(body.itertext())
        text = unicodedata.normalize('NFKC', re.sub(r'\s+', ' ', text))
        if not 2500 <= len(text) <= MAX_PAPER_CHARS:
            return {'status': 'paper_reading_size'}
        return {'status': 'read', 'url': url, 'format': 'pmc_xml', 'pmcid': pmcid,
                'sections': sections, 'text': text, 'xml_sha256': hashlib.sha256(content).hexdigest(),
                'text_sha256': hashlib.sha256(text.encode()).hexdigest()}
    except (requests.RequestException, ValueError, ET.ParseError, KeyError):
        return {'status': 'pmc_unavailable'}


def pmc_pdf_pin(paper):
    if paper.get('source') == 'pnas' and not paper.get('arxiv_id'):
        return PNAS_PMC_PDFS.get(str(paper.get('doi', '')).lower())


def with_pmc_pdf(paper):
    pin = pmc_pdf_pin(paper)
    return {**paper, 'pdf_url': pin[0]} if pin else paper


def read_paper(paper):
    pin = pmc_pdf_pin(paper)
    if pin:
        return read_pdf(with_pmc_pdf(paper))

    if paper.get('source') == 'pnas' and not paper.get('arxiv_id'):
        pmc = read_pmc_xml(paper)
        if pmc['status'] == 'read':
            return pmc
        # A journal PDF may be inaccessible. Only use an author manuscript
        # whose DOI, title and authors were reviewed and bound to this arXiv ID.
        manuscript = PNAS_ARXIV_MANUSCRIPTS.get(str(paper.get('doi', '')).lower())
        if manuscript:
            candidate = {**paper, 'arxiv_id': manuscript}
            reading = read_arxiv_html(candidate)
            if reading['status'] == 'read':
                return {**reading, 'arxiv_id': manuscript}
    return read_pdf(paper)


def read_pdf(paper):
    pin = pmc_pdf_pin(paper)
    url = paper.get('pdf_url', '')
    if not url and paper.get('arxiv_id'):
        url = 'https://arxiv.org/pdf/' + paper['arxiv_id']
    if not (pin and url == pin[0]) and not allowed_pdf(url):
        return read_arxiv_html(paper) if paper.get('arxiv_id') else {'status': 'no_supported_pdf'}
    try:
        # Follow only redirects within the original-source allowlist.
        for _ in range(5):
            with requests.get(url, stream=True, allow_redirects=False, timeout=45,
                              headers={'User-Agent': 'AIEO-Brief (paper reading; https://brief.hamelberg-ai.com)'}) as response:
                if response.is_redirect:
                    if pin:
                        return {'status': 'unsupported_pdf_redirect'}
                    from urllib.parse import urljoin
                    url = urljoin(url, response.headers.get('Location', ''))
                    if not allowed_pdf(url):
                        return read_arxiv_html(paper) if paper.get('arxiv_id') else {'status': 'unsupported_pdf_redirect'}
                    continue
                response.raise_for_status()
                parts = []; size = 0
                for chunk in response.iter_content(65536):
                    size += len(chunk)
                    if size > MAX_PDF_BYTES:
                        return read_arxiv_html(paper) if paper.get('arxiv_id') else {'status': 'pdf_size_limit'}
                    parts.append(chunk)
                try:
                    content = b''.join(parts)
                    if pin and hashlib.sha256(content).hexdigest() != pin[1]:
                        return {'status': 'paper_identity_mismatch'}
                    result = extract_paper(content, paper['original_headline'])
                    if pin and paper['doi'].lower() not in result['text'].split('[PDF page 2]')[0].lower():
                        return {'status': 'paper_identity_mismatch'}
                    return {**result, 'status': 'read', 'url': url, 'format': 'pdf'}
                except Exception as error:
                    if paper.get('arxiv_id'):
                        alternate = read_arxiv_html(paper)
                        if str(error) == 'pdf_invalid_unicode' and alternate.get('status') != 'read':
                            return {'status': 'pdf_invalid_unicode', 'html_status': alternate.get('status')}
                        return alternate
                    raise
        return read_arxiv_html(paper) if paper.get('arxiv_id') else {'status': 'pdf_redirect_limit'}
    except requests.RequestException:
        return read_arxiv_html(paper) if paper.get('arxiv_id') else {'status': 'pdf_unavailable'}
    except ValueError as error:
        return {'status': str(error) if str(error) in ('not_pdf', 'unsupported_pdf', 'paper_identity_mismatch',
                                                       'incomplete_text_extraction', 'paper_reading_size') else 'pdf_text_unreadable'}
    except Exception:
        return {'status': 'pdf_text_unreadable'}


def style_problem(row):
    """Reader-facing research must not require an unexplained acronym glossary."""
    title=row.get('editorial_headline',row.get('headline',''))
    public=' '.join(str(row.get(k,'')) for k in ('editorial_headline','headline','editorial_deck','deck','what_happened','why_it_matters','limitation'))+' '+' '.join(row.get('body_paragraphs',[]))
    if re.search(r'\bwe\s+(?:tested|evaluated|trained|developed|propose[ds]?|introduce[ds]?|demonstrated|found|showed)\b|\bour\s+(?:study|experiment|evaluation|method|results)\b', public, re.I):
        return 'Attribute the study and findings to the paper’s authors; the Brief did not conduct the research.'
    acronyms=set(re.findall(r'\b[A-Z][A-Z0-9-]{1,}\b',public))-{'AI','IT','API','GPU','CPU','PDF','EU','UK','US','USA','UN','NASA'}
    if public.count('?')>1:return 'Use at most one reflective question across the entire brief.'
    if acronyms:return 'Replace unexplained acronyms with everyday words throughout: '+', '.join(sorted(acronyms))
    if re.search(r'\b(native|unified|readiness|benchmark|paradigm|latent|quantization|distillation)\b|with (?:limits|caveats)|abstract.only',title,re.I):
        return 'Rewrite the title around the concrete finding in ordinary words, without method jargon or boilerplate about limits.'
    return ''
