-- Where each survey response was sent from (2026-12-24): the survey card in the hero, or
-- the survey section near the bottom of the page. Rows sent before this column existed
-- stay NULL, which the results page shows as "not recorded". No existing column changes.
ALTER TABLE survey_responses
  ADD COLUMN placement text CHECK (placement IN ('hero', 'bottom'));
