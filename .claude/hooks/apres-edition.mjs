#!/usr/bin/env node
// Hook PostToolUse (Edit, Write, MultiEdit) : contrôles mécaniques du fichier édité.
// Sortie 2 + message sur stderr : Claude voit le problème et le corrige ; sortie 0 sinon.
import { execFileSync } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";

const racine = path.resolve(path.dirname(new URL(import.meta.url).pathname), "../..");

let entree = {};
try {
  entree = JSON.parse(readFileSync(0, "utf8") || "{}");
} catch {
  process.exit(0);
}
const fichier = entree.tool_input?.file_path;
if (!fichier) process.exit(0);
const absolu = path.resolve(fichier);
const relatif = path.relative(racine, absolu);
if (relatif.startsWith("..") || !existsSync(absolu)) process.exit(0);
if (/^(cm|mobile)\/src\/core\//.test(relatif)) {
  console.error(`${relatif} est une copie générée : modifier shared/cm-core/ puis lancer node shared/sync.mjs.`);
  process.exit(2);
}

const ext = path.extname(relatif);
const CODE = new Set([".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".py", ".css"]);
if (!CODE.has(ext)) process.exit(0);

const problemes = [];

function lignesAjoutees() {
  try {
    execFileSync("git", ["ls-files", "--error-unmatch", relatif], { cwd: racine, stdio: "ignore" });
  } catch {
    return readFileSync(absolu, "utf8").split("\n");
  }
  const diff = execFileSync("git", ["diff", "-U0", "HEAD", "--", relatif], { cwd: racine, encoding: "utf8" });
  return diff
    .split("\n")
    .filter((l) => l.startsWith("+") && !l.startsWith("+++"))
    .map((l) => l.slice(1));
}

const COMMENTAIRE = ext === ".py" ? /(^|\s)#|"""/ : /\/\/|\/\*|^\s*\*|\{\/\*/;
const INTERDIT = [
  [/\b\d{1,2}\/\d{1,2}\/20\d\d\b/, "date"],
  [/\b20\d\d-\d\d-\d\d\b/, "date"],
  [/\bNathan\b/, "nom"],
  [/\bUS ?#?\d+|\buser story( cm)? ?#?\d+/i, "numéro d'US"],
  [/\bPR[- ]?#?\d+/, "numéro de PR"],
  [/\b(désormais|anciennement|remplacé par|depuis le \d)/i, "historique"],
];
for (const ligne of lignesAjoutees()) {
  if (!COMMENTAIRE.test(ligne)) continue;
  for (const [motif, quoi] of INTERDIT) {
    if (motif.test(ligne)) {
      problemes.push(`commentaire interdit (${quoi}) : ${ligne.trim().slice(0, 120)}`);
      break;
    }
  }
}

const partie = relatif.split("/")[0];
const eslint = path.join(racine, partie, "node_modules/.bin/eslint");
if ((partie === "cm" || partie === "mobile") && ext !== ".css" && ext !== ".py" && existsSync(eslint)) {
  try {
    execFileSync(eslint, ["--pass-on-unpruned-suppressions", "--no-warn-ignored", path.relative(partie, relatif)], {
      cwd: path.join(racine, partie),
      encoding: "utf8",
      stdio: ["ignore", "pipe", "pipe"],
      timeout: 90_000,
    });
  } catch (e) {
    const sortie = `${e.stdout ?? ""}${e.stderr ?? ""}`.trim();
    if (sortie) problemes.push(`eslint (${partie}) :\n${sortie.split("\n").slice(0, 30).join("\n")}`);
  }
}

if (problemes.length) {
  console.error(`${relatif} :\n- ${problemes.join("\n- ")}`);
  process.exit(2);
}
