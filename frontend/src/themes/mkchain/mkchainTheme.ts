import { defineTheme } from "@astryxdesign/core/theme";
import { neutralTheme } from "@astryxdesign/theme-neutral/built";

/**
 * MKChain: an evidentiary "case file" look.
 * Cool graphite neutrals, the brand's deep teal as the only accent
 * (a lighter teal in dark mode), Inter for the interface and
 * JetBrains Mono for addresses, hashes and figures.
 */
export const mkchainTheme = defineTheme({
  name: "mkchain",
  extends: neutralTheme,
  color: {
    accent: ["#0f766e", "#3fb3a3"],
    neutralStyle: "neutral",
  },
  typography: {
    body: { family: "Inter", fallbacks: "ui-sans-serif, system-ui, sans-serif" },
    heading: { family: "Inter", fallbacks: "ui-sans-serif, system-ui, sans-serif" },
    code: { family: "JetBrains Mono", fallbacks: "ui-monospace, SFMono-Regular, monospace" },
  },
  motion: { character: "crisp" },
});
