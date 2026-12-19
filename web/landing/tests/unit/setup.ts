import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

// jsdom has no layout: give elements a no-op scrollIntoView.
if (typeof Element !== "undefined" && !Element.prototype.scrollIntoView) {
  Element.prototype.scrollIntoView = function scrollIntoView() {};
}

afterEach(() => {
  cleanup();
});
