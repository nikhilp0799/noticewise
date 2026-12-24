/** The survey and "Talk to us" options: stored values and the words shown for them. */

function options<const V extends string>(entries: ReadonlyArray<readonly [V, string]>) {
  return {
    values: entries.map(([v]) => v) as unknown as readonly [V, ...V[]],
    label: Object.fromEntries(entries) as Record<V, string>,
  };
}

export const DOCUMENTS = options([
  ["insurance", "Insurance letters"],
  ["medical_bills", "Medical bills"],
  ["benefits", "Benefit notices"],
  ["bank_debt", "Bank or debt letters"],
  ["rental", "Rental or lease forms"],
  ["school_aid", "School or financial aid"],
  ["tax", "Tax forms"],
  ["legal", "Legal papers"],
]);

export const HAPPENED = options([
  ["missed_deadline", "Missed a deadline"],
  ["paid_more", "Paid more than I should have"],
  ["asked_help", "Had to ask someone for help"],
  ["spent_hours", "Spent hours on it"],
  ["ignored", "Ignored it"],
  ["nothing_wrong", "Nothing went wrong"],
]);
/** "Nothing went wrong" cannot be ticked together with anything else. */
export const NOTHING_WRONG = "nothing_wrong";

export const WOULD_USE = options([
  ["yes", "Yes"],
  ["maybe", "Maybe"],
  ["no", "No"],
]);

export const FAIR_PRICE = options([
  ["only_free", "Only if it's free"],
  ["pay_per_use", "Pay per use"],
  ["about_3", "About $3 a month"],
  ["about_5", "About $5 a month"],
  ["family", "A family plan"],
]);

/** Where a survey response was sent from: the card in the hero, or the bottom section. */
export const PLACEMENTS = options([
  ["hero", "Hero card"],
  ["bottom", "Bottom section"],
]);

export const CONTACT_KINDS = options([
  ["investor", "Investor"],
  ["partner", "Partner organization"],
  ["navigator", "Benefits navigator or legal aid"],
  ["press", "Press"],
  ["potential_user", "Potential user"],
  ["other", "Other"],
]);

export type DocumentValue = (typeof DOCUMENTS.values)[number];
export type HappenedValue = (typeof HAPPENED.values)[number];
export type WouldUseValue = (typeof WOULD_USE.values)[number];
export type FairPriceValue = (typeof FAIR_PRICE.values)[number];
export type Placement = (typeof PLACEMENTS.values)[number];
export type ContactKind = (typeof CONTACT_KINDS.values)[number];

export const WORST_MAX = 280;
export const MESSAGE_MAX = 1000;
export const NAME_MAX = 100;
export const ORG_MAX = 200;
export const EMAIL_MAX = 254;
