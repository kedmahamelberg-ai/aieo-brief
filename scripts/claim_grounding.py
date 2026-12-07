"""Fail-closed publication gate for every public prose field.

The verifier receives original evidence, never writer-selected excerpts or
lossy segment notes. Exact citations are checked locally. Semantic entailment
still requires model judgement; this gate is a risk reduction, not a proof.
"""
import hashlib
import json
import re
from news_reading import VOCABULARY_INSTRUCTIONS

VERSION = 'all-public-fields-grounding-v1'
FIELDS = ('editorial_headline', 'editorial_deck', 'what_happened',
          'why_it_matters', 'for_humans', 'for_ai', 'limitation')
CHECKS = ('source_is_substantive', 'entities_and_roles_preserved',
          'dates_and_event_status_preserved', 'comparators_and_metrics_preserved',
          'provenance_preserved', 'limitations_and_examples_supported',
          'source_position_preserved', 'evidence_type_and_scope_preserved',
          'claims_and_benefits_attributed', 'translated_identity_and_meaning_preserved',
          'country_context_preserved')


def units(draft):
    result = {key: draft[key] for key in FIELDS if draft.get(key)}
    result.update({f'body_paragraphs[{i}]': text for i, text in enumerate(draft.get('body_paragraphs', [])) if text})
    return result


def normalized(text):
    return re.sub(r'\s+', ' ', text).strip()


def pilot_requirement_escalation(draft, sources):
    """Catch a pilot at one institution recast as a requirement there.

    A source can mention a separate institution's requirement in the same
    passage, so checking only for the word ``requirement`` is insufficient.
    """
    public = ' '.join(units(draft).values())
    sentences = [sentence for source in sources for sentence in re.split(r'(?<=[.!?])\s+', normalized(source['evidence']))]
    for sentence in sentences:
        match = re.search(r'\b([A-Z][\w-]*(?:\s+[A-Z][\w-]*){0,3})\s+(?:is|are)\s+piloting\b', sentence)
        if not match:
            continue
        institution = match.group(1)
        asserted = re.search(r'\b' + re.escape(institution) + r'\b[^.!?]{0,80}\b(?:requires?|mandates?)\b', public, re.I)
        supported = any(re.search(r'\b' + re.escape(institution) + r'\b[^.!?]{0,80}\b(?:requires?|mandates?)\b', other, re.I)
                        for other in sentences)
        if asserted and not supported:
            return institution
    return None


def source_catalog(sources):
    """Number all original source text, without selecting or summarizing it."""
    catalog=[]
    for source in sources:
        text=source['evidence']; position=0
        while position<len(text):
            end=min(len(text),position+600)
            if end<len(text):
                boundary=text.rfind(' ',position+300,end)
                if boundary>position:end=boundary
            catalog.append({'quote_id':len(catalog),'source_number':source['source_number'],
                            'quote':text[position:end]})
            position=end
    return catalog


def catalog_schema(schema,draft,catalog):
    result=extend_schema(schema,draft)
    valid=[row['quote_id'] for row in catalog if len(normalized(row['quote']))>=12]
    if not valid:raise ValueError('Original sources have no citable passages.')
    citation=result['properties']['field_reviews']['items']['properties']['citations']['items']
    citation['properties']={'quote_id':{'type':'integer','enum':valid}}
    citation['required']=['quote_id']
    return result


def resolve_citations(result,catalog):
    import copy
    result=copy.deepcopy(result)
    for row in result.get('field_reviews',[]):
        for citation in row.get('citations',[]):
            if 'quote_id' not in citation:continue  # Legacy exact quotes still face validate().
            index=citation['quote_id']
            if type(index) is not int or not 0<=index<len(catalog):
                raise ValueError('Grounding citation references an unknown passage.')
            passage=catalog[index]
            if not 12<=len(normalized(passage['quote']))<=600:
                raise ValueError('Grounding citation references an unusable passage.')
            citation.clear()
            citation.update(source_number=passage['source_number'],quote=passage['quote'])
    return result


def extend_schema(schema, draft):
    import copy
    result = copy.deepcopy(schema)
    result['properties'].update({key: {'type': 'boolean'} for key in CHECKS})
    result['required'].extend(CHECKS)
    result['properties']['field_reviews'] = {
        'type': 'array', 'minItems': len(units(draft)), 'maxItems': len(units(draft)),
        'items': {'type': 'object', 'additionalProperties': False,
                  'properties': {
                      'field': {'type': 'string', 'enum': list(units(draft))},
                      'verdict': {'type': 'string', 'enum': ['supported', 'unsupported', 'uncertain']},
                      'reason': {'type': 'string', 'maxLength': 250},
                      'citations': {'type': 'array', 'maxItems': 6,
                                    'items': {'type': 'object', 'additionalProperties': False,
                                              'properties': {'source_number': {'type': 'integer'},
                                                             'quote': {'type': 'string', 'maxLength': 600}},
                                              'required': ['source_number', 'quote']}}},
                  'required': ['field', 'verdict', 'reason', 'citations']}}
    result['required'].append('field_reviews')
    return result


INSTRUCTIONS = '''\nADVERSARIAL GROUNDING REVIEW:
Review EVERY factual clause of EVERY listed field, including every sentence in each body paragraph, all caveats, implications and examples. Do not rely on the writer's support quotes. Select passages from ORIGINAL SOURCES yourself. A quote merely on the same topic is not support. A field is supported only if ALL its claims are entailed by the cited source context; a plausible inference is not enough. Use uncertain whenever the evidence cannot settle a claim. Reject unsupported negative claims as well as positive claims. Empty optional fields are allowed.
Set each boolean check to true when the draft satisfies that rule, including when that dimension is not mentioned. Review factual content only in non-empty public fields. Empty fields are not unsupported claims and must not cause a failed check. Completeness and required-field checks happen separately before this review. A concise summary may omit unrelated details; reject an omission only when it changes the meaning of a claim that the draft actually makes. Do not require every source date or every comparison in each field. Preserve qualifiers needed for the stated claim.
source_is_substantive: original text contains the relevant article or research, not only navigation, a video caption, login text or a newsletter teaser. Abstracts are allowed only with the matching scope.
entities_and_roles_preserved: keep exact organization, campus, person, title, model versus family, trained classifier versus rules, and singular/plural distinctions in the claims actually made. Omitting a separate source action or detail is not an entity or role change; reject only when an asserted claim changes who did what or which entity is involved.
In particular, a pilot at one institution does not establish a requirement at that institution when the source assigns the requirement to a different institution.
dates_and_event_status_preserved: preserve scheduled versus completed events and estimates versus deadlines; roughly twenty years is not up to twenty years.
comparators_and_metrics_preserved: check each number WITH its denominator, subgroup, metric, baseline, direction and qualifier. Training error is not generalization error. Same trajectory is not equal speed. A worse score than one competitor is not a failure to improve over the base model.
provenance_preserved: published or obtained does not mean leaked, stolen, confidential or unauthorized. Preserve who made each claim.
source_position_preserved: an opinion essay's strong objection must not become a moderate endorsement, balanced discussion or claim that the author avoids condemning the technology. Preserve the actual argument, even when the publication tone is calm. Do not reverse a harmful bypass into a safety safeguard.
evidence_type_and_scope_preserved: distinguish a Perspective, commentary, interview, classroom anecdote, qualitative interviews, survey, experiment and clinical validation. A published Perspective is not experimental evidence. An educator's anecdote is not a population-wide finding. Qualitative interviews cannot prove a causal creativity gain. Preserve abstract-only versus full-paper scope explicitly; do not imply a full-paper reading from an abstract.
claims_and_benefits_attributed: company performance and efficiency claims, product marketing, interview opinions and projected benefits must retain their attribution. A potential time saving is not a measured outcome. An expected AI/operator gain is not independently demonstrated effectiveness.
translated_identity_and_meaning_preserved: check names, titles and ambiguous translated terms against original-language context. Use a conventional name only when supported by the supplied evidence; an uncertain identity must be omitted or rejected, never guessed. Commemorative/travel writing does not imply funeral memorials. Preserve a comparison's target: comparable to staff is not worse than staff just because another scan type scores higher.
country_context_preserved: a publisher's language, country or discovery-stream label does not establish the subject's jurisdiction. US copyright advocacy is not UK law; Dutch schools are not UK schools; a French-language article about Asia is not an event in France. Verify any asserted country against the actual subject and source context.
limitations_and_examples_supported: do not invent critics, warnings, cautions, mixed results, targets, independent confirmation, lab data, hypothetical studies, or practical applications. Do not turn real observations into hypothetical examples. A missing detail may be described only as absent from the supplied material, not absent from the underlying research. A scope statement can cite supplied evidence metadata; a substantive claim cannot be supported by metadata alone.
Return one field_reviews entry for EACH field ID. Each entry must cover ALL clauses, give a verdict, and cite original-language passages using the identifiers required by the schema. Supported entries require citations. False/uncertain, omitted or duplicate fields prevent publication. Never repair text inside the review.\n'''
INSTRUCTIONS += ('\n' + VOCABULARY_INSTRUCTIONS
                 + ' For an allowed neutral gloss, cite the source passage containing the term. '
                 'Do not reject the gloss solely because that passage does not define the term. '
                 'Reject any added system-specific assertion that the passage does not support.\n')


def validate(result, draft, sources):
    expected = units(draft)
    failed = [key for key in CHECKS if result.get(key) is not True]
    rows = result.get('field_reviews')
    if not isinstance(rows, list) or len(rows) != len(expected):
        raise ValueError('Every public field needs a complete grounding review.')
    seen = set()
    source_map = {}
    for source in sources:
        source_map.setdefault(source['source_number'], []).append(normalized(source['evidence']))
    for row in rows:
        if not isinstance(row, dict) or row.get('field') not in expected or row['field'] in seen:
            raise ValueError('Grounding review has an unknown or duplicate field.')
        field = row['field']; seen.add(field)
        if row.get('verdict') != 'supported':
            failed.append(field + ': ' + str(row.get('reason', 'unsupported or uncertain'))[:250])
        citations = row.get('citations')
        if not isinstance(citations, list) or not 1 <= len(citations) <= 6:
            raise ValueError('Grounding review has missing citations.')
        for citation in citations:
            if not isinstance(citation, dict):
                raise ValueError('Grounding citation is malformed.')
            number = citation.get('source_number'); quote = citation.get('quote')
            if type(number) is not int or not isinstance(quote, str) or not 12 <= len(quote) <= 600 or not any(normalized(quote) in text for text in source_map.get(number, [])):
                raise ValueError('Grounding citation is not an exact passage in its original source.')
    if failed:
        raise ValueError('Grounding review rejected: ' + '; '.join(failed))
    return {'version': VERSION, 'public_sha256': hashlib.sha256(json.dumps(expected, sort_keys=True, ensure_ascii=False).encode()).hexdigest(),
            'field_reviews': rows, 'checks': {key: True for key in CHECKS}}
