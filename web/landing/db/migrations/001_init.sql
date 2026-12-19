-- noticewise landing page: survey answers, early-access emails, "Talk to us" messages and
-- per-palette visit counts. Four tables with nothing linking them.
--
-- Never stored, anywhere: IP addresses, user agents, referrers, visitor or device ids.

-- Survey answers. Anonymous: no email, no name, no id that leads to a person.
CREATE TABLE survey_responses (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  created_at timestamptz NOT NULL DEFAULT now(),
  schema_version smallint NOT NULL,
  palette text NOT NULL CHECK (palette IN ('periwinkle_sand', 'harbor_sage', 'slate_teal')),
  theme_override boolean NOT NULL DEFAULT false,
  q1 text[] NOT NULL DEFAULT '{}',
  q2 text[] NOT NULL DEFAULT '{}',
  q3 text NOT NULL,
  q4 text NOT NULL,
  worst text CHECK (char_length(worst) <= 280),
  utm_source text CHECK (char_length(utm_source) <= 64),
  utm_medium text CHECK (char_length(utm_medium) <= 64),
  utm_campaign text CHECK (char_length(utm_campaign) <= 64)
);
CREATE INDEX survey_responses_created_at ON survey_responses (created_at);

-- Early-access emails from the survey, kept apart from the answers. The date only (no
-- time), so a row cannot be matched to an answer by when it arrived. Deleted when early
-- access opens, or 12 months after created_on, whichever comes first.
CREATE TABLE early_access (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  email text NOT NULL CHECK (char_length(email) <= 254),
  created_on date NOT NULL DEFAULT current_date
);
CREATE UNIQUE INDEX early_access_email ON early_access (lower(email));

-- "Talk to us" messages. Used only to reply; deleted 12 months after they arrive.
CREATE TABLE contact_messages (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  created_at timestamptz NOT NULL DEFAULT now(),
  kind text NOT NULL CHECK (
    kind IN ('investor', 'partner', 'navigator', 'press', 'potential_user', 'other')
  ),
  message text NOT NULL CHECK (char_length(message) BETWEEN 1 AND 1000),
  name text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 100),
  email text NOT NULL CHECK (char_length(email) <= 254),
  organization text CHECK (char_length(organization) <= 200)
);
CREATE INDEX contact_messages_created_at ON contact_messages (created_at);

-- Visits per day, palette and channel: counts only, with no visitor id. A visit is a new
-- palette assignment (a first visit, or a return after the 90-day cookie expired).
CREATE TABLE visits (
  day date NOT NULL,
  palette text NOT NULL,
  utm_source text NOT NULL DEFAULT '',
  count integer NOT NULL DEFAULT 0,
  PRIMARY KEY (day, palette, utm_source)
);
