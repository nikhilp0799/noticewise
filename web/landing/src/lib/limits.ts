import { RateLimiter } from "./rate-limit";

/** Per sender (in memory, per instance): 5 sends in 10 minutes, for each form. */
export const SURVEY_LIMITER = new RateLimiter(5, 10 * 60 * 1000);
export const CONTACT_LIMITER = new RateLimiter(5, 10 * 60 * 1000);

/** Across everyone (counted in the database): the backstop when instances are many. */
export const SURVEY_HOURLY_CAP = 300;
export const CONTACT_HOURLY_CAP = 60;
