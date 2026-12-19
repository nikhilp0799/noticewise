/** Fails when a package in package-lock.json has a GPL-family licence or none at all. */
import { readFileSync } from "node:fs";

import { lockPackages, review } from "./licence-policy";

// Packages whose lock entry has no licence field, checked by hand (their own LICENSE file).
const REVIEWED_WITHOUT_FIELD: Record<string, string> = {};

const packages = lockPackages(JSON.parse(readFileSync("package-lock.json", "utf8")));
const { gpl, unknown } = review(packages);
const unreviewed = unknown.filter((p) => !(p.name in REVIEWED_WITHOUT_FIELD));

console.log(`licences: ${packages.length} packages checked`);
for (const p of gpl) console.error(`GPL-family licence: ${p.name}@${p.version} (${p.licence})`);
for (const p of unreviewed) console.error(`no licence declared: ${p.name}@${p.version}`);
if (gpl.length || unreviewed.length) process.exit(1);
console.log("licences: no GPL-family licence, none missing");
