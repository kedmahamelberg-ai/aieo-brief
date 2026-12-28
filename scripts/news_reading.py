"""Bounded checks for news implication boxes; meaning still needs source review."""
import re

VERSION = 'news-concise-effects-v3'


def expand_opening_ai(draft):
    """Expand existing vocabulary after edits; never infer a new AI claim."""
    opening = draft.get('what_happened', '')
    if opening and not re.search(r'\bartificial intelligence\s*\(AI\)', opening, re.I):
        # Define whichever form occurs first, preserving title case. Never
        # infer the topic from boxes, supporting quotes or product names.
        def define(match):
            term=match.group()
            return ('artificial intelligence' if term=='AI' else term)+' (AI)'
        draft['what_happened'] = re.sub(
            r'\b(?:AI|(?i:artificial intelligence))\b',define,opening,count=1)
    return draft
EFFECT_LABELS = {'gain': 'Benefits', 'loss': 'Risks', 'mixed': 'Benefits and risks',
                 'none': 'Context', 'unresolved': 'Context'}
INSTRUCTIONS = '''NEWS READER CONTRACT: For translated news, start with who did what. Replace a long institutional slogan with the specific activity described in the body. Explain what people do before naming a specialist field. For tests, name the tested group and the task in the same sentence as the result. Keep a test score separate from predictions about adoption. Use a concrete example from the source in place of abstract policy language.  Write for a high-school reader aged 14-18 with no AI or business background. Use familiar words in every public field, including the headline and both implication boxes. Explain a necessary technical term where it first appears only if the supplied source supports that explanation. If it does not, replace the jargon with a plain description of the reported action and who is responsible. Never supply a definition from outside knowledge or infer a person's role, nationality or participation. Preserve the difference between registration and attendance. Apply these limits during readability edits too. Prefer concrete people, actions and effects over abstract claims. For example: rules for AI use, rather than governance; put into use, rather than deployment; companies that run AI, rather than operators; models for a particular industry, rather than sector-specific models. Keep each statistic with the group it describes. For a median of an odd number of observations, describe the middle value in order. Never say exactly half are strictly above and half below. Explain journal rankings in plain language. For letters and year-end roundups, identify the relevant contributor or section and keep its claims separate from captions, linked headlines and unrelated entries. A reader’s joke is opinion. When describing a warning, preserve who raised it and whether the harm has happened. When combining reports, keep each count with its source, qualifier and group. Separate everyone present from delegates who took part in a discussion. Never attach a subset’s actions to all attendees. Each implication box is one sentence of at most 25 words. for_humans says who is affected and how. for_ai describes a supported change in what AI can do, where it is used, or the position of companies that build or run it. Advice to a user is not an outcome for AI. Never describe the quality of this summary (for example, a plain-language look). Keep claims attributed and distinguish plans, opinions and reported results. A reported use by people belongs in for_humans even without a measured benefit. A call for rules on AI use belongs in for_ai even before enactment. In both cases describe the specific use or proposal without inferring an effect. If a dimension has relevant source context but no supported benefit or risk, state that context and label it none. Never introduce a box with a field name or a verdict such as none is stated. Leave it empty only if there is no relevant source material; never invent an effect or caveat to fill the box. A qualitative effect or an explicitly proposed benefit is not absent merely because the source reports no measured outcome. Read the complete supplied article, not just its title, introduction or segment notes. Preserve the source's criticism and uncertainty when simplifying. All readability edits must pass the final independent review against the original sources.'''

INSTRUCTIONS += (' In limitation, use ordinary words to name the specific unknown or the verified reading scope. '
                 'Avoid generic boilerplate such as evidence is mixed or not generalizable. '
                 'An opinion or proposal is not an incomplete source just because it reports no measured outcome. '
                 'The page layout places this note at the end, after the implication boxes and source links.')

# Keep the boxes brief without erasing the source’s claim status.
INSTRUCTIONS += (' BRIEF BOXES: Each box is one direct sentence, at most 25 words. '
                 'Lead with the concrete effect, not the author, columnist, article or report. '
                 'Avoid repeated phrases such as the author says, the article describes or the report gives no measured result. '
                 'The headline and body can establish whose opinion it is; retain can, could, plans or another short qualifier '
                 'when needed so a prediction or opinion never becomes a proven fact. Keep specific attribution when it is '
                 'essential to understand a disputed or company-reported result. Put reading limits at the end of the article, '
                 'not in every box. Keep a specific safety or capability limit in the box when it is the actual implication. '
                 'An implication may be a benefit, a risk, both, or neither. Assess people and AI tools/companies independently. '
                 'A benefit to an AI company can harm people. New rules are not automatically harm, wider use is not automatically '
                 'a benefit to people, and advice to people is not automatically a gain for AI. Do not force a positive result '
                 'or manufacture balance. The final original-source reviewer assigns each box its own effect label.')

ATTRIBUTION_PADDING = re.compile(
    r'^\s*(?:the\s+)?(?:author|columnist|writer|professor|article|column|report|notice|introduction)\s+'
    r'(?:says|argues|describes|reports|gives|explains|discusses|notes|suggests)\b', re.I)

BOX_JARGON = re.compile(
    r'\b(?:governance|deploy(?:ment|ments)|ecosystems?|augment(?:s|ed|ation)?|'
    r'operators?|multimodal|inference|workflows?|sector-specific|full-stack|'
    r'operational capabilities|system performance|at scale|EIOS|FOD-Diffusion)\b', re.I)
META_COPY = re.compile(
    r'\b(?:plain-language look|this explains|this reads as|the evidence describes|'
    r'(?:human outcome|change to AI tools or their use)\s*:\s*none is stated|no explicit (?:human|AI)[- ]side outcome)\b', re.I)


def draft_punctuation_problem(draft):
    fields = ('editorial_headline', 'editorial_deck', 'what_happened',
              'why_it_matters', 'for_humans', 'for_ai', 'limitation')
    for field in fields:
        if re.search(r'(?<=[A-Za-z]),(?=[A-Za-z])', str(draft.get(field) or '')):
            return f'News plain English: add a space after the comma in {field}.'
    if any(re.search(r'(?<=[A-Za-z]),(?=[A-Za-z])', str(text))
           for text in draft.get('body_paragraphs') or []):
        return 'News plain English: add a space after the comma in the body.'
    return ''


INSTRUCTIONS += (
    ' Keep the full name of the institution in the original, including words such as International Studies. '
    'For a course or workshop describe what people saw or studied. Do not infer changes to the AI itself. '
    'Prefer concrete counts and actions over terms like application returns or business continuity. '
    'For search statistics say how often a page appeared and how often someone clicked it. '
    'For proposals name the proposer and the specific people covered. Do not promise the proposed result.'
)


def draft_style_problem(draft):
    # Run before the existing readability edit, including the headline and deck.
    for field in ('editorial_headline','editorial_deck','what_happened','why_it_matters',
                  'for_humans','for_ai','limitation','body_paragraphs'):
        value=draft.get(field) or ''
        for sentence in value if isinstance(value,list) else [value]:
            if re.search(r'\b(?:application returns|business continuity)\b',sentence,re.I):
                return f'News plain English: describe the concrete result in {field} using source wording.'
            if (re.search(r'\b(?:click-through rate|impressions)\b',sentence,re.I)
                    and re.search(r'\b(?:clicks?|search console|analytics)\b',sentence,re.I)
                    and not re.search(r'\b(?:appeared|appears?|shown|displayed|how often)\b',sentence,re.I)):
                return f'News plain English: explain search counts in {field} or omit the technical term.'

    return style_problem(draft)


def style_problem(draft):
    for field in ('for_humans', 'for_ai'):
        text = str(draft.get(field) or '').strip()
        if not text:
            continue
        if re.search(r'\b(?:source|story|article|report)\s+(?:describes|states|identifies|gives|reports)\s+'
                     r'(?:none\b|no\s+(?:(?:direct|specific)\s+)?(?:effect|impact|change)s?\b)', text, re.I):
            return (f'News plain English: in {field}, describe what people or AI providers face '
                    'or leave the field empty if unsupported. Avoid commentary about missing evidence.')
        if BOX_JARGON.search(text):
            return f'News plain English: explain or replace specialist wording in {field}: {BOX_JARGON.search(text).group()}'
        if META_COPY.search(text):
            return f'News plain English: {field} must describe a source-supported effect, not the summary.'
        if ATTRIBUTION_PADDING.search(text):
            return f'News plain English: lead {field} with the effect instead of repeated attribution.'
        # An internal country abbreviation is not a sentence boundary.
        # A following capital still counts as a possible new sentence.
        sentence_text = re.sub(r'\b(?:U\.S|U\.K)\.(?=\s+[a-z])',
                               lambda match: match.group().replace('.', ''), text)
        sentences = [s for s in re.split(r'(?<=[.!?])\s+', sentence_text) if s]
        if len(text.split()) > 25 or len(sentences) > 1:
            return f'News plain English: keep {field} within one sentence and 25 words.'
    return ''


def validate_effects(effects, draft):
    """Require an independent reading for both boxes, including neutral ones."""
    if not isinstance(effects, dict) or set(effects) != {'human', 'ai'}:
        raise ValueError('News box effects: both independent labels are required.')
    for axis, field in (('human', 'for_humans'), ('ai', 'for_ai')):
        if effects[axis] not in EFFECT_LABELS:
            raise ValueError('News box effects: unknown direction.')
        if not str(draft.get(field) or '').strip() and effects[axis] != 'none':
            raise ValueError('News box effects: an empty box cannot claim a benefit or risk.')
    return dict(effects)


def prepare_display(rows):
    """Always show a label; use the reviewed box meaning, not stale axis prose."""
    for row in rows:
        if row.get('kind') != 'news':
            continue
        effects = row.get('box_effects')
        if effects is not None:
            validate_effects(effects, row)
        for axis, field in (('human', 'for_humans'), ('ai', 'for_ai')):
            direction = (effects or {}).get(axis, row.get(axis + '_direction', 'none'))
            if not str(row.get(field) or '').strip():
                direction = 'none'
            row[axis + '_direction'] = direction
            row[axis + '_label'] = EFFECT_LABELS[direction]
    return rows


PROSE_INSTRUCTIONS = (
    'DIRECT PROSE: Lead with the people, action, argument or finding. Establish the source and claim type once; '
    'do not repeatedly start sentences with the article, the report or the authors. Retain specific attribution '
    'for disputed allegations, opinions and company claims. Keep qualifications that change the meaning of a claim, '
    'such as a study sample, an unresolved allegation or a tested limitation. Do not repeat the same caveat across '
    'the deck, body, boxes and final note. Do not add generic negatives such as no measured results, no technical '
    'assessment, or it does not report what happened at the meeting to an announcement or opinion. Describe '
    'plans as plans and questions as questions. Leave limitation empty when no material uncertainty needs a note. '
    'An abstract, preview, chart caption or video introduction is not a complete source: obtain the full source '
    'or choose a relevant accessible replacement before writing. Never conceal missing source access with wording.'
)
INSTRUCTIONS += ' ' + PROSE_INSTRUCTIONS

INSTRUCTIONS += (' Expand AI once as artificial intelligence (AI) in the opening account; '
                 'this is a vocabulary expansion, not a claim about capabilities. '
                 'Do not add generic definitions such as AI can write or answer questions unless the source says so. '
                 'For each implication box, find a source-supported effect or a concrete proposed outcome. ' 
                 'Explain realistic implications directly tied to the source, with could or if when not yet realised. ' 
                 'A recommendation for inclusive education or an Arabic-language AI model can have potential effects on people or AI, even without measured outcomes. '
                 'If the source supports no relevant effect or concrete proposed outcome for that side, leave that field empty. '
                 'Do not manufacture a benefit from the supplied axis, an organization gaining reach, '
                 'a training event, or a general claim that AI is useful. Empty means no supported box claim; '
                 'never write that the source proves there was no effect. Preserve specific attribution '
                 'for company expectations and opinions in the box itself when needed.')
INSTRUCTIONS += (' Preserve the named publisher of the supplied page. If an aggregator credits '
                 'another outlet, do not attribute the aggregator\'s summary to that outlet '
                 'or imply you read the credited outlet\'s full original article.')
INSTRUCTIONS += (' Keep the publisher, the writer and the study organizers distinct. '
                 'A guest article does not make its publisher a researcher or the writer an employee of that publisher. '
                 'Name study participants only when the original identifies them; otherwise attribute the findings to the source report. '
                 'Do not invent an affiliation from where an article was published.')

# One closed convention is shared by writing, editing and independent review.
# It permits vocabulary explanations, never a new assertion about this system.
VOCABULARY_INSTRUCTIONS = (
    'READING VOCABULARY: Prefer ordinary words already supported by the source. '
    'If a necessary source term needs explanation, these neutral glosses are allowed: '
    'machine learning = software learning patterns from examples; '
    'AI agent = AI software that carries out tasks; '
    'CT = computed tomography, a type of medical scan; '
    'fine-tuning = adapting a model with further training; '
    'multimodal = working with more than one type of information. '
    'A gloss explains the term only. It never establishes what this particular system does, '
    'its accuracy, safety, benefit, patient outcome, autonomy or use of private records. '
    'Every such substantive clause still needs original-source support. '
    'Do not expand model-name suffixes such as 70B into parameter counts unless the original '
    'explicitly supplies that unit. Preserve who did what, the counted subgroup, and plans '
    'versus completed work. Omit an unnecessary specialist term instead of inventing an explanation.'
)
INSTRUCTIONS += ' ' + VOCABULARY_INSTRUCTIONS
