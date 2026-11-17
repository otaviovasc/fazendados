import assert from "node:assert/strict";
import { ANALISE_TABS, analiseTabPath } from "./routes.ts";

for (const tab of ANALISE_TABS) {
  assert.equal(analiseTabPath(tab.to), `/analise/${tab.to}`);
}

assert.equal(analiseTabPath("producao-individual"), "/analise/producao-individual");
