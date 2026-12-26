-- The planned-price test and the "Remind me" button (2026-12-25). Two new tables of daily
-- counts, with no visitor id and nothing linking them to answers or emails. No existing
-- table changes, so the deploy already live keeps working once this is applied.

-- Visitors assigned each planned price (the nw_offer cookie), per day. Like visits: a new
-- assignment is counted once; bots and ?theme= or ?offer= reviews are not counted.
CREATE TABLE offer_visits (
  day date NOT NULL,
  offer text NOT NULL CHECK (offer IN ('case_pass', 'pack_3')),
  count integer NOT NULL DEFAULT 0,
  PRIMARY KEY (day, offer)
);

-- Clicks per day and button: "Remind me" in the Letter X-ray, and each price option. At
-- most one per button per page view. Clicks made while reviewing are kept apart (review).
CREATE TABLE clicks (
  day date NOT NULL,
  target text NOT NULL CHECK (target IN ('reminder', 'offer_case_pass', 'offer_pack_3')),
  review boolean NOT NULL DEFAULT false,
  count integer NOT NULL DEFAULT 0,
  PRIMARY KEY (day, target, review)
);
