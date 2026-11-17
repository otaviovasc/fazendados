import assert from "node:assert/strict";
import { describe, it } from "node:test";
import type { FarmState, MilkingShift } from "../../../domain/types.ts";
import { DEFAULT_FILTERS, buildFacets, buildReport, recordsToCsv, resolveRange } from "./report.ts";
import { filtersFromParams, filtersToParams } from "./filters.ts";

const TODAY = "2026-11-16";

function fixture(): FarmState {
  const animals = ["Mimosa", "Estrela", "Nova", "Sem Medição", "Visitante"].map((name, i) => ({
    id: `a${i + 1}`,
    farmId: "f1",
    name,
    status: "ativo" as const,
  }));
  const groups = [
    { id: "g1", farmId: "f1", name: "Lote 1", milkingsPerDay: 2 as const },
    { id: "g2", farmId: "f1", name: "Lote 2", milkingsPerDay: 1 as const },
  ];
  const assignments = [
    { id: "as1", animalId: "a1", groupId: "g1", start: "2026-07-01", end: null },
    { id: "as2", animalId: "a2", groupId: "g1", start: "2026-07-01", end: null },
    { id: "as3", animalId: "a3", groupId: "g2", start: "2026-07-01", end: null },
    { id: "as4", animalId: "a4", groupId: "g2", start: "2026-07-01", end: null },
  ];
  const sessions: FarmState["sessions"] = [];
  const measurements: FarmState["measurements"] = [];
  const session = (date: string, groupId: string, shift: MilkingShift) => {
    const id = `${date}-${groupId}-${shift}`;
    sessions.push({ id, farmId: "f1", date, groupId, shift, status: "concluido", origin: "manual" });
    return id;
  };
  const measure = (sessionId: string, animalId: string, liters: number) =>
    measurements.push({ id: `${sessionId}-${animalId}`, sessionId, animalId, liters });

  // Mimosa: 4 dias completos, queda nos 2 últimos. Estrela: falta a tarde em 29/07.
  const days = ["2026-07-08", "2026-07-15", "2026-07-22", "2026-07-29"];
  const mimosa = [10, 10, 7, 7];
  days.forEach((date, i) => {
    const m = session(date, "g1", "manha");
    measure(m, "a1", mimosa[i]);
    measure(m, "a2", 8);
    if (date !== "2026-07-29") {
      const t = session(date, "g1", "tarde");
      measure(t, "a1", mimosa[i]);
      measure(t, "a2", 8);
    }
    const u = session(date, "g2", "unica");
    if (date === "2026-07-29") {
      measure(u, "a3", 9); // Nova: primeira Medição no último dia
      measure(u, "a5", 7); // Visitante: sem Lotação registrada
    }
  });

  return {
    farm: { id: "f1", name: "Sítio" },
    user: { id: "u1", name: "U", username: "u", farmId: "f1" },
    farmBoundary: null,
    animals,
    groups,
    assignments,
    pastures: [],
    installations: [],
    occupancies: [],
    productions: [],
    sessions,
    measurements,
    collections: [],
    feedItems: [],
    feedEntries: [],
    feedingEvents: [],
    financialEntries: [],
    captures: [],
    proposals: [],
    audit: [],
  };
}

describe("relatório de produção individual", () => {
  const state = fixture();
  const all = { ...DEFAULT_FILTERS, preset: "tudo" as const };

  it("atalhos contam Controles, não dias corridos", () => {
    assert.deepEqual(resolveRange(state, { ...DEFAULT_FILTERS, preset: "ultimo" }, TODAY), { start: "2026-07-29", end: "2026-07-29" });
    assert.deepEqual(resolveRange(state, { ...DEFAULT_FILTERS, preset: "3c" }, TODAY), { start: "2026-07-15", end: "2026-07-29" });
    const facets = buildFacets(state, DEFAULT_FILTERS, TODAY);
    assert.equal(facets.periods.find((p) => p.preset === "tudo")!.redundant, true, "4 datas: 'Todos' = 'Últimos 6'");
  });

  it("não calcula Litros/dia em dia incompleto e não trata ausência como zero", () => {
    const estrela = buildReport(state, all, TODAY).animals.find((a) => a.animalId === "a2")!;
    assert.equal(estrela.days.length, 4);
    assert.equal(estrela.comparableValues, 3);
    assert.equal(estrela.days.at(-1)!.value, null);
    assert.match(estrela.days.at(-1)!.gap!, /Controle da tarde não registrado/);
    assert.equal(estrela.mean, 16);
  });

  it("compara o último Controle com o anterior usando os mesmos Animais, pulando dia incompleto", () => {
    const lote1 = buildReport(state, all, TODAY).groups.find((g) => g.groupId === "g1")!;
    assert.equal(lote1.step!.targetDate, "2026-07-22");
    assert.equal(lote1.step!.previousDate, "2026-07-15");
    assert.equal(lote1.step!.pairs, 2);
    assert.equal(lote1.step!.delta, -3);
    assert.equal(lote1.step!.direction, "caiu");
    const manha = buildReport(state, { ...all, shift: "manha" }, TODAY).groups.find((g) => g.groupId === "g1")!;
    assert.equal(manha.step!.targetDate, "2026-07-29");
    assert.equal(manha.step!.direction, "estavel");
  });

  it("destaca o Animal que se afasta da própria referência, com datas declaradas", () => {
    const report = buildReport(state, { ...all, shift: "manha" }, TODAY);
    const mimosa = report.animals.find((a) => a.animalId === "a1")!;
    assert.deepEqual(mimosa.signal!.referenceDates, ["2026-07-08", "2026-07-15", "2026-07-22"]);
    assert.equal(mimosa.signal!.reference, 10);
    assert.equal(mimosa.signal!.delta, -3);
    assert.equal(mimosa.signal!.notable, true);
    assert.deepEqual(report.signals.map((a) => a.name), ["Mimosa"]);
    assert.ok(report.outliers.some((o) => o.record.animalId === "a1" && o.reason === "distante_da_mediana"));
  });

  it("separa lacunas: Controle incompleto, sem Lotação, começou a ser medido, sem Medição", () => {
    const report = buildReport(state, all, TODAY);
    assert.deepEqual(report.incompleteControls.map((c) => [c.date, c.groupName, c.missingShifts]), [["2026-07-29", "Lote 1", ["tarde"]]]);
    assert.equal(report.totals.noAssignment, 1);
    assert.equal(report.totals.otherGroup, 0);
    assert.deepEqual(report.startedAnimals.map((a) => a.name), ["Nova", "Visitante"]);
    assert.deepEqual(report.unmeasuredAnimals.map((a) => [a.name, a.groupName]), [["Sem Medição", "Lote 2"]]);
    const lote2 = report.groups.find((g) => g.groupId === "g2")!;
    assert.equal(lote2.expected, 8);
    assert.equal(lote2.expectedMeasured, 1);
  });

  it("cobertura do Animal usa só os Controles em que ele era esperado ou foi medido", () => {
    const nova = buildReport(state, all, TODAY).animals.find((a) => a.animalId === "a3")!;
    assert.equal(nova.relevantDays, 4);
    assert.equal(nova.measuredDays, 1);
  });

  it("mantém totais coerentes com os filtros aplicados", () => {
    const filtered = buildReport(state, { ...all, groupId: "g1", shift: "tarde" }, TODAY);
    assert.equal(filtered.totals.sessions, 3);
    assert.equal(filtered.totals.measurements, 6);
    assert.equal(filtered.records.every((r) => r.groupId === "g1" && r.shift === "tarde"), true);
    const one = buildReport(state, { ...all, animalId: "a2" }, TODAY);
    assert.equal(one.records.every((r) => r.animalId === "a2"), true);
    const comparable = buildReport(state, { ...all, onlyComparable: true }, TODAY);
    assert.deepEqual(comparable.animals.map((a) => a.name), ["Estrela", "Mimosa"]);
    const missing = buildReport(state, { ...all, groupId: "g2", animalId: "a1" }, TODAY);
    assert.deepEqual(missing.selectedAnimalWithoutData, { name: "Mimosa" });
  });

  it("facetas mostram só Turnos possíveis para o Lote", () => {
    const facets = buildFacets(state, { ...all, groupId: "g2" }, TODAY);
    assert.deepEqual(facets.shifts.filter((s) => s.available).map((s) => s.shift), ["unica"]);
    assert.equal(facets.animals[0].measuredDays > 0, true, "Animais medidos primeiro");
  });

  it("exporta CSV com vírgula decimal", () => {
    const report = buildReport(state, { ...all, animalId: "a1" }, TODAY);
    const csv = recordsToCsv(report.records, new Map([["g1", "Lote 1"]]));
    assert.match(csv.split("\n")[1], /^2026-07-29;Lote 1;Manhã;Mimosa;;7,0;Lote 1;/);
  });

  it("serializa filtros na URL ida e volta", () => {
    const filters = { ...DEFAULT_FILTERS, preset: "personalizado" as const, from: "2026-07-01", to: "2026-07-31", groupId: "g1", shift: "manha" as const, animalId: "a1", onlyComparable: true };
    assert.deepEqual(filtersFromParams(filtersToParams(filters)), filters);
    assert.deepEqual(filtersFromParams(new URLSearchParams("turno=xyz&periodo=abc")), DEFAULT_FILTERS);
  });
});
