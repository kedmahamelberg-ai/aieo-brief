"""Source-matched LinkedIn targets; names alone never establish an identity."""
import json
import re
from datetime import date
from urllib.parse import urlparse


def mentions_for(topic, root, today=None):
    path = root / 'config/social-linkedin-identities.json'
    registry = json.loads(path.read_text()) if path.exists() else {'identities': []}
    material = ' '.join(topic.get(key, '') for key in ('headline', 'hook', 'fact'))
    today = today or date.today()
    found = []
    for identity in registry.get('identities', []):
        if not any(re.search(r'(?<![\w-])' + re.escape(alias) + r'(?![\w-])', material, re.I)
                   for alias in identity.get('aliases', [])):
            continue
        parsed = urlparse(identity.get('profile_url', ''))
        checked = date.fromisoformat(identity['verified_on'])
        if (parsed.scheme != 'https' or parsed.hostname not in ('www.linkedin.com', 'linkedin.com')
                or not re.fullmatch(r'/(?:company|school|in)/[A-Za-z0-9_-]+/?', parsed.path)
                or not identity.get('identity_evidence') or not identity.get('verification_urls')
                or not 0 <= (today - checked).days <= 180):
            raise ValueError('LinkedIn identity needs renewed official verification: ' + identity['name'])
        found.append({**identity, 'native_selection_required': True,
                      'placement': 'after_hashtags', 'caption_text': '@' + identity['name']})
    return found


def mention_errors(item, saved=None):
    if item.get('platform') != 'linkedin':
        return []
    errors = []
    mentions = item.get('linkedin_mentions', [])
    caption = item.get('caption', '')
    if mentions:
        tail = '\n'.join(mention['caption_text'] for mention in mentions)
        if not caption.endswith(tail) or caption.rfind('#') >= caption.find(tail):
            errors.append('LinkedIn mentions must appear after the hashtags')
        if any(not mention.get('identity_evidence') or not mention.get('verification_urls')
               or mention.get('placement') != 'after_hashtags' for mention in mentions):
            errors.append('LinkedIn mention lacks official identity evidence')
        if saved is not None:
            if saved.get('linkedin_mentions_verified_after_save') is not True:
                errors.append('Native LinkedIn mentions were not verified after saving')
            if saved.get('saved_linkedin_mention_urls') != [mention['profile_url'] for mention in mentions]:
                errors.append('Saved LinkedIn mentions differ from the verified targets')
    return errors
