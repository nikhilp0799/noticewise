/**
 * Removes what looks like personal detail from the survey's free-text answer before it is
 * stored: email addresses, phone-like numbers (7 or more digits with separators) and any
 * run of 5 or more digits (case, account and ID numbers). Dates and prices survive.
 */

export const REMOVED = "[removed]";

const EMAIL = /[^\s@]+@[^\s@]+\.[^\s@]+/g;
const PHONE_LIKE = /\+?\(?\d[\d\s().-]{5,}\d/g;
const DIGIT_RUN = /\d{5,}/g;

function digits(s: string): number {
  return (s.match(/\d/g) ?? []).length;
}

export function redact(text: string): string {
  return text
    .replace(EMAIL, REMOVED)
    .replace(PHONE_LIKE, (m) => (digits(m) >= 7 ? REMOVED : m))
    .replace(DIGIT_RUN, REMOVED);
}
