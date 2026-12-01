# Step 2A — Synthetic notice generator (plan)

- **Status:** built 2026-11-30. What differs from the plan is recorded under
  [Implementation notes](#implementation-notes). The realism fixes found in the first
  sample review are planned under [Revision 2](#revision-2--realism-fixes-2026-11-30).
- **Scope:** README Step 2, items 1–2 only: templates, plus synthetic fill with exact ground
  truth.
- **Out of scope here:** phone photos, augmentation, DVC, audio, template-based splits.

## Goal

`noticewise data generate --n 200 --seed 0 --out data/synthetic/<run_id>` writes realistic
fake benefit notices as PDF and PNG files. It also writes exact ground truth for every
printed field, including where each field is printed. A notice prints several dates and
several numbers. The data must let us measure whether a reader can tell them apart: above
all, the response deadline versus every other date.

## Decisions

The decisions from the first review, recorded here so later steps can cite them:

1. **No "distractor" concept in the data.**
   - Every date, number, amount and phone number is labelled ground truth with a **role**:
     - dates: `response_deadline`, `hearing_request_deadline`, `coverage_end_date`,
       `notice_date`, `printed_date`, `date_of_birth`;
     - IDs: `case_number`, `reference_id`, `form_number`, `page_number`;
     - amounts: `monthly_income_on_file`, `monthly_income_limit`, `monthly_premium`;
     - phone numbers: `office_phone`, `tty_phone`.
   - The main extraction target is `response_deadline`.
   - `hearing_request_deadline` is a real deadline that the assistant must also report.
   - "Distractor" exists only later, as a property of a specific eval question (Step 8).
2. **Seeds** for each notice are derived with SHA-256 of `"<run seed>:<index>"`. Python's
   built-in `hash()` is never used, because it is randomized per process.
3. **Reproducibility.**
   - WeasyPrint and PyMuPDF are pinned to exact versions.
   - Fonts are committed to the repo and their SHA-256 hashes recorded.
   - The same machine must produce byte-identical output; this is tested.
   - Across machines, boxes are compared with a **0.5 pt tolerance** and everything else
     exactly. This is not byte-for-byte; see [Reproducibility](#reproducibility).
4. **Long fields.**
   - Dates, IDs, phone numbers and amounts must print on one line (`white-space: nowrap`).
   - Each requested-document item and each address line is its own field with its own
     span, so every box is tight.
   - These longer fields may wrap. A wrapped occurrence gets one box per printed line, all
     sharing the same `occurrence` index.
5. **Accepted as proposed:**
   - Committed OFL fonts.
   - A `.gitignore` exception so `data/templates/` is tracked.
   - SSN masked on most layouts and full only on the pre-filled form.
   - An invented jurisdiction, "State of Westmark".
   - A default run ID, and refusing to write into a directory that isn't empty unless
     `--overwrite` is given.
6. **SSN-like numbers** use area 900–999 and group 01–49. SSA never issues 9xx areas, and
   ITINs (real IRS IDs that also start with 9) only use groups 50–65, 70–88, 90–92 and 94–99.

## Approach

```
configs/data.yaml ──► DataConfig (pydantic) ──┐
                                             ▼
(seed, index) ─SHA-256─► per-notice Random + Faker ──► drawn values (dates, IDs, amounts…)
                                             │
data/templates/<type>/<layout>/ (Jinja2) ──► HTML with one marked span per field occurrence
                                             │
                                   WeasyPrint ──► PDF + anchors (page, x, y per span id)
                                             │
                       PyMuPDF character stream ──► boxes per occurrence; PNG per page
                                             │
                           Notice (validated) ──► ground_truth.jsonl + manifest.json
```

1. **Values first, then print.**
   - All values are drawn before rendering.
   - The layout decides how a value is printed: dates as long (`December 15, 2026`),
     numeric (`12/15/2026`, zero-padded) or abbreviated (`Dec. 15, 2026`), with English
     month names coded in our own source so the output never depends on the system locale.
   - Ground truth stores the printed `text` and the normalized `value`.
2. **Marking.**
   - Templates print fields only through `field(key)`.
   - It emits `<span class="nw-f" id="nw--<key>--<k>">text</span>`, where `k` counts that
     field's occurrences.
   - Printing a field's text without the macro is caught by the uniqueness check in step 3.
3. **Locating (no guessing).**
   - For each page, PyMuPDF's characters are joined into a whitespace-normalized stream,
     with a space between lines.
   - The field's normalized text is searched in that stream, and the matched characters'
     boxes are grouped by line into one box per line.
   - The number of matches across the whole document must equal the number of marked
     spans with that text. Each match must be on its anchor's page and start within the
     configured tolerance of that anchor.
   - Otherwise `GroundTruthError` names the notice, field, page and what was found.
   - Ligatures and automatic hyphenation are switched off in CSS.
4. **Pages.**
   - Layouts break pages explicitly and declare their page count in `layout.yaml`.
   - Each page prints "Page X of N" as a `page_number` field.
   - If the PDF's page count differs from the declared count, rendering fails.
5. **Coverage of roles.**
   - Ground truth contains only fields the layout printed.
   - Every notice type lists its required fields in config. For `coverage_renewal_request`
     these are `response_deadline`, `notice_date`, `case_number`, `office_name`,
     `office_phone`, at least one requested document, the recipient name and address.
   - A layout that misses one fails.

## Schema (`src/noticewise/data/schema.py`)

Every model is frozen with `extra="forbid"`. Boxes are in PDF points, origin top-left (the
PyMuPDF convention), rounded to 0.01 pt.

| Model | Fields |
|---|---|
| `BBox` | `page` ≥ 0, `occurrence` ≥ 0, `x0 < x1`, `y0 < y1` |
| `DateField` | `role: DateRole`, `text`, `value: date`, `boxes` (≥1) |
| `IdField` | `role: IdRole`, `text`, `value: str`, `boxes` |
| `MoneyField` | `role: AmountRole`, `label`, `text`, `value: Decimal` (≥0, 2 dp, JSON string), `boxes` |
| `PhoneField` | `role: PhoneRole`, `text`, `value` (`+1NPA55501xx`, validated), `boxes` |
| `SSNField` | `text` (masked or full, as printed), `value` (`9AA-GG-SSSS`, area 900–999, group 01–49, validated), `boxes` |
| `TextField` | `role: TextRole` (`office_name`, `recipient_name`, `address_line`, `program_name`), `text`, `value`, `boxes` |
| `RequestedDocument` | `kind` (e.g. `proof_of_income`), `text`, `value`, `boxes` |
| `Recipient` | `name`, `address_lines` (≥1), `ssn \| None` |
| `NoticeFields` | `dates`, `ids`, `amounts`, `phones`, `texts`, `requested_documents` (≥1) |
| `Notice` | `notice_id`, `index`, `seed`, `notice_type`, `template_id`, `template_version`, `language`, `page_count`, `pdf_path`, `png_paths`, `recipient`, `fields` |

Validators:

- Exactly one of each of `response_deadline`, `notice_date`, `case_number`, `office_phone`.
  Other roles appear at most once, except `page_number` (once per page) and `address_line`.
- `response_deadline` is after `notice_date`.
- No other date has the same value or printed text as `response_deadline`. That is a
  constraint on generation, which ensures the target is unambiguous. It doesn't make the
  other dates less real.
- Every box's `page` is less than `page_count`. Occurrences are numbered 0..k-1.

## Fake-data rules

- **Seeding:** each notice gets its own `random.Random` and `Faker("en_US")`, seeded from the
  derived per-notice seed. Faker's version is pinned in `uv.lock` and recorded in the
  manifest.
- **SSN-like numbers:** area 900–999, group 01–49, serial 0001–9999.
- **Phone numbers:** `(NPA) 555-01xx`. The area codes come from config.
- **Addresses:**
  - a Faker building number and street name, sometimes with an apartment;
  - a town from an invented list in config, in the "State of Westmark" (`WM`);
  - a ZIP code in 00100–00499, a range that isn't assigned.
- **Case numbers and reference IDs:** prefix plus digits from config, e.g. `WM-RN-` and 8
  digits.
- **Dates**, with ranges from config:
  - `notice_date`: drawn from a window, on weekdays only;
  - `printed_date`: 0–3 days before the notice date;
  - `response_deadline`: notice date + 10–30 days, moved to Monday if it lands on a weekend;
  - `hearing_request_deadline`: notice date + 90 days;
  - `coverage_end_date`: the last day of the month, 1–2 months after the deadline;
  - `date_of_birth`: from Faker, ages 0–90.

  With these offsets, every other date differs from the deadline by construction. The
  schema validator checks it again.

## Config (`configs/data.yaml`, validated by `DataConfig`)

Contents:

- render settings: DPI, anchor tolerance, cross-machine box tolerance;
- the notice-date window;
- the jurisdiction: names, towns, ZIP range, area codes;
- one block per notice type: languages, required fields, deadline offsets, ID formats, the
  pool of requested documents, amount ranges and labels, and program name.

Adding a notice type means adding a config block and a template folder, with no code
changes. The config hash is the SHA-256 of the canonical JSON dump of the validated config.

## File layout

```
configs/data.yaml
data/templates/
  SOURCES.md                    # public notice each layout's structure is modelled on
  _fonts/                       # OFL fonts + licences + FONTS.md (source URL, commit, SHA-256)
  _shared/{base.html.j2, base.css}
  coverage_renewal_request/
    layout_a_letter/            # classic agency letter, 1 page
    layout_b_summary_box/       # notice summary box top-right, 1 page
    layout_c_prefilled_form/    # renewal form with pre-filled answers, 2 pages, full SSN
    layout_d_action_table/      # "what we need / due by" table, 1 page
    layout_e_two_column/        # contact sidebar + rights page, 2 pages
      (each: layout.yaml, notice.html.j2, style.css)
src/noticewise/data/
  schema.py   config.py   fakes.py   render.py   locate.py   generate.py   compare.py
src/noticewise/cli.py           # + `noticewise data generate`; heavy imports happen inside
tests/data/                     # schema, fakes, locate, templates, determinism, golden
```

A layout's `template_version` is the SHA-256 of its files plus `_shared/` and `_fonts/`.

## Output (`data/synthetic/<run_id>/`)

```
pdf/<notice_id>.pdf
png/<notice_id>_p<k>.png
ground_truth.jsonl     # one Notice per line, in index order, paths relative to the run dir
manifest.json          # seed, n, run settings, config SHA-256, template ids + versions + counts,
                       # page totals, DPI, font hashes, library versions
```

The default run ID is `<types>-s<seed>-n<n>-<config_sha[:8]>`. The command refuses to write
into a directory that isn't empty unless `--overwrite` is given.

## Reproducibility

- **Same machine:** the same seed, config, templates and fonts must give byte-identical
  `ground_truth.jsonl`, and also identical PDFs and PNGs. This is tested.
  - PDF creation and modification dates are fixed through `dcterms` meta tags.
  - The PDF `/ID` is fixed through `pdf_identifier`, set to the notice's hash.
- **Across machines** (macOS dev vs Ubuntu CI): system libraries such as Pango and HarfBuzz
  differ, so glyph positions can differ by fractions of a point, and bytes will differ.
  - `noticewise.data.compare` compares two ground-truth files: every field exactly, and box
    coordinates within **0.5 pt**.
  - A small golden file generated on macOS is committed. CI regenerates it on Ubuntu and
    compares within that tolerance, so drift between machines is measured rather than
    assumed.

## Dependencies

- **Optional extra `data`:** `jinja2`, `faker`, `weasyprint==70.0`, `pymupdf==2.2` (both
  pinned exactly). They are not part of the base install.
  - `make install` and CI use `uv sync --all-extras`.
  - Without the extra, `noticewise data generate` exits with an install hint, and the rest
    of the CLI works.
- **System libraries for WeasyPrint (as documented for 70.0):**
  - macOS: `brew install pango`. If a library can't be loaded, the docs recommend
    `DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib`.
  - Ubuntu (wheels): `libpango-1.0-0 libharfbuzz0b libpangoft2-1.0-0 libharfbuzz-subset0`.
- **mypy `--strict` is unchanged.** Libraries without type information get minimal local
  stubs, never `ignore_missing_imports`.

## Tests

- **Schema:** round-trip, plus rejection of extra keys, bad boxes, duplicate required roles,
  deadline ≤ notice date, another date equal to the deadline, SSN outside 900–999 or 01–49,
  phone outside 555-01xx, and a box page ≥ `page_count`.
- **Fakes:** hypothesis properties for SSN and phone ranges, deadline offsets and weekday
  rules, and every other date differing from the deadline.
- **Templates:** every layout renders, has its declared page count, prints every required
  field, and embeds only the committed fonts.
- **Boxes:** for every box of every field, the text inside the box is extracted again from
  the PDF and compared with `field.text`. Wrapped occurrences are compared line by line.
- **Locate errors:** an unmarked duplicate, a missing field and a wrong page all raise
  `GroundTruthError`.
- **Determinism:** same seed gives byte-identical JSONL, PDFs and PNGs. A different seed
  gives different output. `--n 3` equals the first 3 notices of `--n 6`.
- **SSN safety:** every SSN-shaped string in every rendered PDF's text has area 900–999 and
  group 01–49.
- **CLI:** end-to-end run into `tmp_path`, refusal of a non-empty `--out`, and the install
  hint when the extra is missing.
- **Golden:** the generated output matches the committed golden file within 0.5 pt.

## Implementation notes

These are the ways the build differs from the plan above, or found something the plan did
not expect.

- **WeasyPrint anchors are boxes.**
  - The 70.0 docs describe `Page.anchors` as `(x, y)` points.
  - In practice they are `(x0, y0, x1, y1)` boxes, and for a wrapped inline element the box
    covers only the first line.
  - Every element with an `id` becomes an anchor.
  - The local stub `typings/weasyprint/` records the real shape.
- **Field marking.** Fields are marked by a Python callable `f(key)` that the generator
  passes into each template, instead of a Jinja macro file. Shared markup lives in
  `_shared/base.html.j2`.
- **Office address lines** became fields (role `office_address_line`). As plain text, an
  office address could print identically to the recipient's last address line, and the
  locator would correctly reject that as an unmarked duplicate.
- **Fonts.**
  - PT Sans replaced Lato, because each Lato file is about 650 KB, over the repository's
    500 KB large-file limit.
  - The fonts and their `OFL.txt` licences are excluded from the whitespace fixers in
    pre-commit, so they stay byte-for-byte as published.
- **Building numbers** come from the seeded RNG, not from Faker, which can produce leading
  zeros ("090 Jacob Garden").
- **PyMuPDF and `filterwarnings = error`.**
  - Importing PyMuPDF emits SWIG `DeprecationWarning`s ("builtin type SwigPyPacked has no
    `__module__` attribute").
  - When pytest turns them into errors, the exception fires inside native module
    initialisation and the interpreter segfaults: `python -W error -c "import pymupdf"`
    alone exits with code 139.
  - Only those three exact messages are ignored in `pyproject.toml`. Every other warning is
    still an error.
- **mypy `--strict` is unchanged.**
  - PyMuPDF's `Page.get_text` and `pymupdf.open` are unannotated.
  - Each is called in exactly one typed helper (`page_rawdict`, `open_pdf` in
    `noticewise.data.locate`).
- **Checking boxes.**
  - PyMuPDF's `get_textbox(rect)` also returns characters that merely touch the rectangle.
    It gives `" December 15, 2026."` for the date's own box.
  - The box test therefore uses `text_in_rect`, which keeps only characters whose centre is
    inside the box.
- **Source for layout C.** The pre-filled form's structure comes from CMS's model renewal
  form, because the California MC 216 URL returned a bot-check page (see
  `data/templates/SOURCES.md`).
- **Regenerating the golden file** is `make golden`. It writes to
  `data/synthetic/_golden/`, which is gitignored, and copies the JSONL into
  `tests/data/golden/`.

## Revision 2 — realism fixes (2026-11-30)

Reviewing the 10-notice sample showed notices that no agency would send. The figures below
are from that sample.

### Problems found

1. **Amounts are drawn independently.** One notice printed income $3,927.61 above a
   $2,167.00 limit, with a $141 premium.
2. **Pages are sparse.** They lack the boilerplate that real notices carry, and that a
   reader has to skip past.
3. **Names are all `en_US`**, with no accented characters.
4. **Faker street suffixes** include "Island", "Turnpike" and "Radial".
5. **Office phone and TTY numbers** have unrelated area codes.
6. **One deadline per notice**, so there is no case with several due dates.
7. **"Received by" and "postmarked by"** are not distinguished.

### Changes

1. **Amounts are generated jointly.**
   - Household size (1–6) sets the monthly income limit: `base + per_person × (size − 1)`.
   - Income is drawn as a fraction of that limit, always strictly below it.
   - The premium comes from a sliding-scale tier table in config, keyed on income ÷ limit.
     The lowest tier is $0.
   - Household size becomes a printed field (role `household_size`, text such as
     `3 people`). The amounts can then be checked against what is on the page.
   - A schema validator requires income < limit.
   - A config-aware check (`noticewise.data.consistency`) verifies the limit formula and
     the premium tier. It runs during generation, so an inconsistent notice stops the run,
     and in tests on every generated notice.
2. **Boilerplate on every layout,** from shared Jinja macros in
   `_shared/boilerplate.html.j2`, with original wording:
   - a nondiscrimination statement;
   - a general rights paragraph;
   - a language-assistance block with taglines in English, Spanish, Haitian Creole,
     Portuguese, Vietnamese, Chinese (Simplified) and Arabic.

   Each tagline prints the language-line phone number, a field with role
   `language_line_phone` that appears once per tagline. All the 2A guarantees still hold:
   every occurrence is marked, every printed text is unambiguous, and every box is exact.
   Arabic lines use `dir="rtl"`, and the phone number sits in its own left-to-right
   element. Page counts may grow; each layout's `layout.yaml` declares the new count, and a
   mismatch still fails the run.

   *Caveat:* the translations are my own, not a professional translator's. They should be
   reviewed by native speakers before any of this text is shown to real people.
3. **Names from several cultures,** with weights in config:
   - Faker `en_US`, `es_MX`, `pt_BR` and `fr_FR`;
   - Faker `zh_CN` romanized names;
   - curated Vietnamese names, because Faker `vi_VN` returns English placeholder first
     names ("John Hoàng");
   - curated Haitian names, because Faker has no Haitian locale.

   Recipient names never wrap (hyphenated names such as "Jean-Baptiste" could otherwise
   break at the hyphen).
4. **Fonts that render every character.**
   - PT Sans and PT Serif are missing 49 Vietnamese characters, so they are replaced by
     Be Vietnam Pro (sans) and Noticia Text (serif). IBM Plex Mono stays; it already covers
     Vietnamese.
   - Tajawal is added for Arabic.
   - For Chinese, a subset of Noto Sans SC is added. The full font is 17 MB, so it is
     instanced at weight 400 and subset to the characters the templates use. It is renamed
     `NW CJK Subset`, because its licence reserves the name "Source".
   - The subset is rebuilt from the recorded upstream file by
     `noticewise data subset-cjk-font`.
   - **No-tofu tests:** every character of every rendered span must be in the cmap of the
     committed font that drew it; only committed fonts may be embedded; and every name from
     every name source must be covered by the sans, serif and mono faces.
5. **Addresses** use curated street names with residential suffixes only (St, Ave, Rd, Ln,
   Ct, Dr, Pl, Way). An apartment or unit line is added about 25% of the time.
6. **Phones.**
   - The state has three area codes.
   - Each office's main and TTY numbers share an area code.
   - The language line is a third, distinct number.
   - Everything stays in 555-0100…0199.
7. **New layout `layout_f_staggered_table`.**
   - Every requested item has its own due date, with role `item_deadline` and `item` set to
     the index of its requested document.
   - At least two items, and all the item dates are distinct.
   - `response_deadline` is the earliest item deadline, printed in a summary line.
   - The schema checks that the earliest item deadline equals `response_deadline`, that
     every item index is valid, and that no non-item date collides with an item deadline.
8. **Deadline semantics.**
   - `NoticeFields.deadline_type` ∈ {`received_by`, `postmarked_by`}, drawn per notice (35%
     postmarked).
   - Every layout words its deadlines to match: "We must receive … by" vs "postmarked by".
   - The hearing-request deadline is always "received by".

### Re-measure

Regenerate the golden file, then re-run the 200-notice benchmark and report the same
metrics as before, plus pages per notice.

### Revision 2 — implementation notes

- **Arabic beside a phone number broke text extraction.**
  - MuPDF joins everything on one baseline into a single line, in drawing order. Next to
    right-to-left text, the language-line number's `(` and the space before it were drawn
    out of place, so its exact text could not be found.
  - The locator caught this: the number was marked 7 times but found 6.
  - Two fixes:
    1. The Arabic tagline row stays left-to-right, and only its text cell is `dir="rtl"`.
    2. Lines that contain right-to-left characters are read in page order (by x).
  - Lines with no right-to-left text keep MuPDF's order unchanged. A locator test
    reproduces the merged line.
- **fontTools has no type information.**
  - It gets minimal stubs in `typings/fontTools/`.
  - An exemption from the naming lint rules for those stubs was refused as loosening lint.
    The stubs therefore don't declare fontTools' camelCase names (`getBestCmap`,
    `instantiateVariableFont`); those resolve through typed `__getattr__` fallbacks, and
    `noticewise.data.fonts` converts every such result to a typed value immediately.
  - The lint and mypy settings are unchanged.
- **Faker quirks.**
  - `vi_VN` first names are English placeholders, so Vietnamese names come from curated
    lists.
  - `es_MX` data contains the misspelling "Rodríquez" (for Rodríguez). It was kept at
    first, then corrected so that an unintended misspelling is not baked into the dataset.
    Each name source can carry a `corrections` map of whole-word fixes, and es_MX maps
    Rodríquez to Rodríguez.
- **Translation provenance.** `configs/data.yaml` records that the taglines are
  machine-written and unreviewed (`tagline_translations`). Every run manifest copies this,
  and `SOURCES.md` lists it under Known limitations.
- **Wording consistency.** A review of the sample found one layout saying "if we do not
  receive the items" in a postmark notice. It is now neutral. A test checks that every
  postmark notice mentions "postmark" and that no "received by" notice does.
- **Page counts.** Layouts A, D and F are now 2 pages, and C and E stay at 2. B stays one
  dense page. A worst-case test (4 longest documents, apartment line, longest names, town
  and street) checks that every layout still fits its declared page count.
