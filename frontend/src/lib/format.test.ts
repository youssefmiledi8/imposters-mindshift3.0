import { describe, expect, it } from "vitest";
import { fmtEnergy, fmtPct, fmtScore, fmtUsd, fmtWater, tokenMethodLabel } from "./format";

describe("formatters", () => {
  it("scales energy and water units", () => {
    expect(fmtEnergy(0.0123)).toBe("12.3 mWh");
    expect(fmtEnergy(2.5)).toBe("2.50 Wh");
    expect(fmtEnergy(1500)).toBe("1.50 kWh");
    expect(fmtWater(12)).toBe("12.0 mL");
    expect(fmtWater(2500)).toBe("2.50 L");
  });
  it("formats money including tiny and negative amounts", () => {
    expect(fmtUsd(0)).toBe("$0.00");
    expect(fmtUsd(0.000123)).toBe("$0.00012");
    expect(fmtUsd(-0.0005)).toBe("-$0.00050");
    expect(fmtUsd(null)).toBe("—");
  });
  it("formats scores and percentages", () => {
    expect(fmtScore(0.876)).toBe("88");
    expect(fmtPct(41.256)).toBe("41.3%");
  });
  it("labels exact vs estimated token counts", () => {
    expect(tokenMethodLabel("gemini_count_tokens")).toContain("exact");
    expect(tokenMethodLabel("tiktoken:o200k_base")).toContain("estimate");
  });
});
