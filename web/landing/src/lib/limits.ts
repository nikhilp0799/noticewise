import { RateLimiter } from "./rate-limit";

/** Per sender (in memory, per instance): 5 sends in 10 minutes, for each form. */
export const SURVEY_LIMITER = new RateLimiter(5, 10 * 60 * 1000);
export const CONTACT_LIMITER = new RateLimiter(5, 10 * 60 * 1000);
export const EARLY_ACCESS_LIMITER = new RateLimiter(5, 10 * 60 * 1000);
/** Clicks: a person reviewing a few buttons, reloading, stays well under this. */
export const CLICK_LIMITER = new RateLimiter(30, 10 * 60 * 1000);

/** Across everyone (counted in the database): the backstop when instances are many. */
export const SURVEY_HOURLY_CAP = 300;
export const CONTACT_HOURLY_CAP = 60;
/** Per day: early_access keeps the date only, so its cap counts today's rows. */
export const EARLY_ACCESS_DAILY_CAP = 500;
export const CLICK_DAILY_CAP = 5000;
