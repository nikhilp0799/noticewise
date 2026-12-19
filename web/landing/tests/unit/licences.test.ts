import { readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

import { isGpl, lockPackages, review } from "../../scripts/licence-policy";

describe("npm licence policy", () => {
  it.each([
    ["MIT", false],
    ["GPL-3.0-or-later", true],
    ["AGPL-3.0-only OR LicenseRef-Commercial", true],
    ["(MIT OR GPL-3.0)", false],
    ["LGPL-3.0-or-later", false],
    ["Apache-2.0 AND LGPL-3.0-or-later", false],
    ["GNU General Public License v2 (GPLv2)", true],
  ])("%s -> %s", (licence, gpl) => expect(isGpl(licence)).toBe(gpl));

  it("reads the lock and flags GPL-family and missing licences", () => {
    const lock = {
      packages: {
        "": { version: "0.1.0" },
        "node_modules/a": { version: "1.0.0", license: "MIT" },
        "node_modules/b/node_modules/c": { version: "2.0.0", license: "AGPL-3.0" },
        "node_modules/d": { version: "3.0.0" },
      },
    };
    const pkgs = lockPackages(lock);
    expect(pkgs.map((p) => p.name)).toEqual(["a", "c", "d"]);
    const { gpl, unknown } = review(pkgs);
    expect(gpl.map((p) => p.name)).toEqual(["c"]);
    expect(unknown.map((p) => p.name)).toEqual(["d"]);
    expect(lockPackages({})).toEqual([]);
  });

  it("passes for this project's lock", () => {
    const { gpl, unknown } = review(
      lockPackages(JSON.parse(readFileSync("package-lock.json", "utf8"))),
    );
    expect(gpl).toEqual([]);
    expect(unknown).toEqual([]);
  });
});
