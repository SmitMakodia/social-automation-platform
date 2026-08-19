import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const tokens = readFileSync(join(here, "..", "styles", "tokens.css"), "utf8");

const VALIDATED = {
  light: {
    surface: "#faf7f2",
    series: [
      "#2f6fb0",
      "#d05f28",
      "#16a06f",
      "#c98f0a",
      "#d4779b",
      "#0f7a2e",
      "#5b46b8",
      "#cf4340",
    ],
  },
  dark: {
    surface: "#1b1815",
    series: [
      "#4a89cf",
      "#c25522",
      "#149160",
      "#a87400",
      "#c9648b",
      "#12923a",
      "#9284e0",
      "#dd6260",
    ],
  },
};

const failures = [];

function blockFor(selector) {
  const index = tokens.indexOf(selector);
  if (index === -1) return null;
  const start = tokens.indexOf("{", index);
  let depth = 0;
  for (let cursor = start; cursor < tokens.length; cursor += 1) {
    if (tokens[cursor] === "{") depth += 1;
    if (tokens[cursor] === "}") {
      depth -= 1;
      if (depth === 0) return tokens.slice(start, cursor);
    }
  }
  return null;
}

const lightBlock = tokens.slice(0, tokens.indexOf("@media"));
const darkBlock = blockFor(':root[data-theme="dark"]');

if (!darkBlock) {
  failures.push(
    'No :root[data-theme="dark"] block. The dark palette must be declared under the toggle scope as well as the media query, or the theme toggle cannot beat the OS setting.',
  );
}

if (!tokens.includes("@media (prefers-color-scheme: dark)")) {
  failures.push(
    "No prefers-color-scheme block. Viewers on the default system setting would never get dark mode.",
  );
}

for (const [mode, expected] of Object.entries(VALIDATED)) {
  const block = mode === "light" ? lightBlock : darkBlock;
  if (!block) continue;

  expected.series.forEach((hex, index) => {
    const pattern = new RegExp(`--series-${index + 1}:\\s*${hex}\\s*;`, "i");
    if (!pattern.test(block)) {
      failures.push(
        `${mode} --series-${index + 1} is not the validated value ${hex}. ` +
          "Chart series colours passed a colourblind separation check as a set. " +
          "Re-run the palette validator before changing one.",
      );
    }
  });
}

const perModeRoles = [
  "--plane",
  "--surface-1",
  "--surface-2",
  "--ink-primary",
  "--ink-secondary",
  "--ink-muted",
  "--grid-line",
  "--axis-line",
  "--brand",
  "--seq-100",
  "--seq-700",
];

const modeInvariantRoles = [
  "--status-good",
  "--status-warning",
  "--status-serious",
  "--status-critical",
];

for (const role of perModeRoles) {
  if (!lightBlock.includes(`${role}:`)) {
    failures.push(`Light palette is missing the ${role} token.`);
  }
  if (darkBlock && !darkBlock.includes(`${role}:`)) {
    failures.push(
      `Dark palette is missing the ${role} token. Every surface, ink and ramp role must be ` +
        "redefined per mode, or the dark theme borrows a light value.",
    );
  }
}

for (const role of modeInvariantRoles) {
  if (!lightBlock.includes(`${role}:`)) {
    failures.push(`Status role ${role} is not defined on :root.`);
  }
  if (darkBlock && darkBlock.includes(`${role}:`)) {
    failures.push(
      `Status role ${role} is redefined in the dark block. Status colours are reserved and ` +
        "mode-invariant so a state never changes meaning between themes.",
    );
  }
}

if (failures.length) {
  console.error("Palette check failed:\n");
  for (const failure of failures) console.error(`  - ${failure}`);
  process.exit(1);
}

console.log(
  `Palette check passed: ${VALIDATED.light.series.length} series colours in both modes, ` +
    `${perModeRoles.length} per-mode roles and ${modeInvariantRoles.length} reserved status roles present.`,
);
