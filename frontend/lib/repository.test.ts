import { describe, expect, it } from "vitest";
import { statusLabel } from "./repository";

describe("statusLabel", () => {
  it("labels analysis states", () => {
    expect(statusLabel("analyzing")).toBe("Analyzing");
    expect(statusLabel("ready")).toBe("Ready");
  });
  it("handles an unknown state", () => expect(statusLabel("mystery")).toBe("Unknown"));
});
