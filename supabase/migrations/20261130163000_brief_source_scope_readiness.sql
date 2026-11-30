-- Reconcile legacy "full_source" labels with the source-scope checks used by
-- editorial generation. A digest or read-more teaser cannot make a record
-- source-ready merely because an older acquisition stamped it full_source.
CREATE OR REPLACE VIEW public.brief_event_evidence_readiness AS
WITH normalized AS (
  SELECT event_id, event_title, evidence_basis,
         lower(regexp_replace(coalesce(evidence_text, ''), '[[:space:]]+', ' ', 'g')) AS body
  FROM public.brief_event_source_evidence
), scoped AS (
  SELECT *,
         evidence_basis = 'full_source' AND NOT (
           (body LIKE '%the story in brief%'
            AND body LIKE '%what this means for your career%'
            AND body LIKE '%original reporting%')
           OR (body LIKE '%view larger image%' AND body LIKE '%阅读全文%')
         ) AS qualified_full_source
  FROM normalized
)
SELECT event_id,
       max(event_title) AS event_title,
       count(*)::integer AS source_count,
       count(*) FILTER (WHERE qualified_full_source)::integer AS full_source_count,
       count(*) FILTER (WHERE evidence_basis = 'source_excerpt')::integer AS source_excerpt_count,
       count(*) FILTER (WHERE evidence_basis = 'discovery_snippet')::integer AS discovery_snippet_count,
       count(*) FILTER (WHERE evidence_basis = 'headline_only' OR evidence_basis IS NULL)::integer AS headline_only_count,
       CASE
         WHEN count(*) FILTER (WHERE qualified_full_source) >= 2 THEN 'strong_multi_source'
         WHEN count(*) FILTER (WHERE qualified_full_source) >= 1
              AND count(*) > count(*) FILTER (WHERE qualified_full_source) THEN 'mixed_with_full_source'
         WHEN count(*) FILTER (WHERE qualified_full_source) = 1 THEN 'single_full_source'
         WHEN count(*) FILTER (WHERE evidence_basis IN ('source_excerpt', 'discovery_snippet')) >= 1 THEN 'contextual_only'
         ELSE 'headline_only'
       END AS editorial_evidence_level,
       count(*) FILTER (WHERE evidence_basis = 'full_source' AND NOT qualified_full_source)::integer AS invalid_full_source_count
FROM scoped
GROUP BY event_id;
