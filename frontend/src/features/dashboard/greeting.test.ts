import { describe, expect, it } from "vitest";

import { greetingFor } from "./greeting";

const at = (hour: number) => new Date(2026, 11, 6, hour, 30);

describe("greetingFor", () => {
  it.each([
    [0, "Good morning"],
    [11, "Good morning"],
    [12, "Good afternoon"],
    [17, "Good afternoon"],
    [18, "Good evening"],
    [23, "Good evening"],
  ])("at %i o'clock says %s", (hour, expected) => {
    expect(greetingFor(at(hour), "Maya Rahman")).toBe(`${expected}, Maya`);
  });

  it("uses only the first word of the name and ignores surrounding space", () => {
    expect(greetingFor(at(9), "  Ada   Lovelace ")).toBe("Good morning, Ada");
  });

  it("drops the name when there is none", () => {
    expect(greetingFor(at(9), null)).toBe("Good morning");
    expect(greetingFor(at(9), "   ")).toBe("Good morning");
  });
});
