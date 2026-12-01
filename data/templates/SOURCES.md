# Template sources

Every layout's **structure** is based on a public U.S. government sample notice or form:
where the boxes, tables, address blocks, headings and page breaks go. **All wording is
original.** No sentence was copied from any agency document. Every name, agency, town,
number and date in the generated notices is invented (see `configs/data.yaml`).

Each source below was opened and checked on 2026-11-30. Some sites block automated
downloads, so the URLs may need a browser.

## coverage_renewal_request

### `layout_a_letter` — classic agency letter (style A)

- **Source:** Centers for Medicare & Medicaid Services (CMS), *Eligibility-Related
  Determination Notices State Toolkit, Tool #4: Model Notices* (June 26, 2017), Notice 4
  (a request for proof of income, PDF page 16).
  <https://www.medicaid.gov/state-resource-center/mac-learning-collaboratives/downloads/model-notices.pdf>
- **Structure borrowed:**
  - a letterhead band with a round seal and a rule under it;
  - the recipient address on the left, with a date / letter-ID column on the right;
  - the due date stated inside a heading;
  - a bulleted list of the documents, then numbered ways to send them;
  - a contact footer with the page number.
- **Difference:** the source is an application notice, not a renewal. Our layout adds a
  coverage-end paragraph and a fair-hearing paragraph.

### `layout_b_summary_box` — summary box top right (style B)

- **Source:** Internal Revenue Service, sample Notice CP14 (6 pages, sample dated
  January 30, 2018). <https://www.irs.gov/pub/notices/cp14_english.pdf>. The explainer page
  <https://www.irs.gov/individuals/understanding-your-cp14-notice> no longer links to the
  sample.
- **Structure borrowed:**
  - the sender and address at the top left;
  - a ruled box at the top right with notice number, notice date, masked ID, contact phone
    and "Page X of Y";
  - a large headline giving the respond-by date;
  - a narrow explanation column next to a ruled summary table.
- **Difference:** the source is a tax-balance notice. We use the box layout for a coverage
  renewal, mask the SSN as `XXX-XX-` plus the last 4 digits, and leave out the payment stub.

### `layout_c_prefilled_form` — pre-filled renewal form, 2 pages (style C)

- **Source:** CMS, model *Medicaid Renewal Form* (revised model renewal form, 13 pages,
  file created September 2015).
  <https://www.medicaid.gov/state-resource-center/downloads/mac-learning-collaboratives/revised-model-renewal-form.pdf>
- **Structure borrowed:**
  - a cover page with a title, an address block, and a right column with the date, a bold
    respond-by date and an ID;
  - shaded full-width label/content rows;
  - numbered parts that show the information on file next to blank correction fields and
    checkboxes;
  - a signature line;
  - a contact footer with the page number on every page.
- **Difference:** we use 2 pages instead of 13, and the full SSN is printed in the
  "what we have" column. It is always a never-issued 9xx number.
- **Note:** the plan named California DHCS form MC 216 as a candidate. Its URL returned a
  bot-check page during verification, so it was not used.

### `layout_d_action_table` — action table (style D)

- **Source:** CMS / Health Insurance Marketplace, *90 Day Warning Notice
  (Citizenship-Immigration)*, June 2026 set. It is inside the ZIP
  <https://www.cms.gov/files/zip/warningnoticesenglish6-11-26.zip>, which is listed on
  <https://www.cms.gov/marketplace/applications-and-forms/notices>.
- **Structure borrowed:**
  - an agency header with a rule under it;
  - the notice date and IDs opposite the address block;
  - a centred title;
  - a ruled table with one row per item to provide and a "submit by" date column.
- **Difference:** our table lists renewal documents. A second table lists the coverage-end
  date and the fair-hearing deadline.

### `layout_e_two_column` — two columns with a rights page (style E)

- **Source:** CMS, *Sample Part B Medicare Summary Notice* (annotated guide to a 4-page
  notice dated March 1, 2020).
  <https://www.cms.gov/medicare/medicare-general-information/msn/downloads/sample-part-b-medicare-summary-notice.pdf>,
  linked from <https://www.cms.gov/medicare/coverage/summary-notice>.
- **Structure borrowed:**
  - "Page X of Y" at the top right;
  - a shaded ID/contact panel in the left column, beside the main content;
  - a separate final page explaining appeal rights, with the appeal-by date in a box.
- **Difference:** the source is a claims summary. We keep the two-column first page and the
  rights page with its boxed deadline, and replace the claims table with the
  document request.

### `layout_f_staggered_table`: action table with a due date per item (style D, variant)

- **Source:** the same CMS / Health Insurance Marketplace warning notice as
  `layout_d_action_table`. Its table gives every row its own "submit by" date.
- **Structure borrowed:**
  - one table row per item, with a due-date column whose dates differ from row to row;
  - a summary line ahead of the table that states the first due date.
- **Difference:** the rows are renewal documents (2 to 4), each with its own deadline. The
  earliest is also printed as the response deadline. A second page carries the information
  used, contacts and the shared boilerplate.

## Shared boilerplate (`_shared/boilerplate.html.j2`)

Every layout now prints a nondiscrimination statement, a rights paragraph and a block of
language-assistance taglines.

- **Inspiration:** their presence and structure follow the general shape of the
  nondiscrimination notices and taglines that U.S. health-coverage notices carry: a short
  rights statement, a contact number with TTY, and one line per language with a phone
  number.
- **Wording:** all of it, including the Spanish, Haitian Creole, Portuguese, Vietnamese,
  Chinese and Arabic taglines, was written for this project. No agency text was copied.
- **Caveat:** the translations have not been reviewed by native speakers.

## Known limitations

- **Tagline translations are unreviewed.** The Spanish, Haitian Creole, Portuguese,
  Vietnamese, Chinese and Arabic taglines in `_shared/boilerplate.html.j2` were
  machine-written for this project. Native speakers have not reviewed them. They are good
  enough to give the documents realistic multilingual density for extraction research, but
  they must not be shown to real people until they are reviewed.
- **Every run records this.** The manifest's `tagline_translations` field (source
  `machine-written`, `reviewed_by_native_speakers: false`) comes from `configs/data.yaml`.
  Update it there once a review has happened.
