"""Cross-check a social example against the wider source figures in its article."""
import re


def scope_errors(overview, copy):
    """High-precision checks only. These cannot replace a full source read."""
    text = ' '.join(copy.casefold().split())
    source = ' '.join(overview.casefold().split())
    errors = []
    jobs = re.search(r'\bsupport (more than |over |up to |about |nearly )?(\d[\d,]*) jobs\b', source)
    if jobs and re.search(r'\b\d[\d,]* (?:new )?jobs\b', text):
        qualifier = (jobs[1] or '').replace('more than ', 'over ')
        count = jobs[2].replace(',', '')
        normalized = re.sub(r'(?<=\d),(?=\d)', '', text.replace('more than ', 'over '))
        key = r'\bsupport(?:ing|s)? ' + re.escape(qualifier + count) + r' jobs\b'
        match = re.search(key, normalized)
        if not match:
            errors.append('Keep the portfolio total, qualifier and jobs supported distinct from project hires')
        elif re.search(r'\b(?:expect\w*|projected|forecast\w*)\b[^.!?]{0,80}\bsupport\b', source):
            if not re.search(r'\b(?:expect\w*|projected|forecast\w*|could|would|estimat\w*)\b[^.!?]{0,80}$',
                             normalized[:match.start()]):
                errors.append('Preserve the jobs forecast as a projection')
    if 'strongly recommends' in source and 'high-impact' in source and re.search(
            r'\bmust review (?:all |the )?(?:ai )?translations\b', text):
        errors.append('Separate recommended review from compulsory high-impact revision')
    if re.search(r'licenses and [\d,]+ robotics kits', source) and 'separate donation' in text:
        errors.append('Do not split a jointly reported donation')
    return errors


def topic_scope_errors(topic):
    overview = topic.get('brief_overview', '')
    copy = ' '.join(topic.get(k, '') for k in ('hook', 'fact', 'closing_question'))
    return scope_errors(overview, copy) if overview else []
