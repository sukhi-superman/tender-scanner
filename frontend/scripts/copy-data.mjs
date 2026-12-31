// Puts the scanner's output where the site can fetch it. DATA_DIR overrides the source folder.
import { cpSync, existsSync, mkdirSync } from "node:fs";
const from = process.env.DATA_DIR || "../data";
mkdirSync("public/data", { recursive: true });
for (const f of ["tenders.json", "runs.json"]) {
  if (existsSync(`${from}/${f}`)) cpSync(`${from}/${f}`, `public/data/${f}`);
}
