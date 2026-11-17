// Relatório de produção individual — derivação somente leitura.
//
// Contexto: Análise leiteira. Comando: nenhum (consulta).
// Lê: Controles leiteiros, Medições individuais, Animais, Lotes e Lotações já
// carregados pela Sessão (escopo da Fazenda vem do bootstrap autenticado).
// Escreve: nada.
// Invariantes respeitadas:
// - Ausência de Medição nunca vira zero; dia incompleto não entra em Litros/dia.
// - Litros/dia nunca mistura Lotes de 1 e 2 ordenhas: toda comparação é por Lote.
// - Medição individual não é Produção diária; somas são "soma das Medições".
// - Comparações exibem datas, amostra e Cobertura (D-021).
// - Sinais são observações para conferir, nunca diagnóstico ou causa.
import type {
  FarmState,
  ISODate,
  IndividualMilkMeasurement,
  MilkControlSession,
  MilkingShift,
} from "../../../domain/types";

// ---------- Parâmetros transparentes ----------

/** Valores comparáveis mínimos para um Animal entrar em comparação. */
export const MIN_VALUES_FOR_COMPARISON = 3;
/** Controles anteriores do Lote usados como referência de cada Animal. */
export const SIGNAL_REFERENCE_DATES = 3;
/** Valores anteriores mínimos do Animal para haver referência. */
export const SIGNAL_MIN_REFERENCE = 2;
/** Afastamento mínimo (além do movimento típico do Lote) para destacar. */
export const SIGNAL_MIN_RATIO = 0.15;
export const SIGNAL_MIN_LITERS_DAILY_2X = 2;
export const SIGNAL_MIN_LITERS_OTHER = 1.5;
/** Leitura fora do padrão: distância da mediana do próprio Animal no Turno. */
export const OUTLIER_MIN_LITERS = 2;
export const OUTLIER_MIN_RATIO = 0.3;
export const OUTLIER_MIN_REFERENCE = 3;
/** Manhã × tarde: fora das cercas de Tukey do Lote e com diferença mínima. */
export const SHIFT_RATIO_MIN_SAMPLE = 20;
export const SHIFT_RATIO_MIN_LITERS = 2;
/** Variação do Lote abaixo disto é descrita como "praticamente estável". */
export const STABLE_RATIO = 0.03;

export const SHIFT_ORDER: MilkingShift[] = ["manha", "tarde", "unica"];
export const SHIFT_NAME: Record<MilkingShift, string> = {
  manha: "Manhã",
  tarde: "Tarde",
  unica: "Ordenha única",
};

// ---------- Tipos ----------

export type ShiftFilter = "todos" | MilkingShift;
export type PeriodPreset = "ultimo" | "3c" | "6c" | "tudo" | "personalizado";

export interface ReportFilters {
  preset: PeriodPreset;
  /** Usados quando preset = "personalizado". */
  from: ISODate | null;
  to: ISODate | null;
  groupId: string | null;
  shift: ShiftFilter;
  animalId: string | null;
  /** Somente Animais com valores comparáveis suficientes no período. */
  onlyComparable: boolean;
}

export const DEFAULT_FILTERS: ReportFilters = {
  preset: "6c",
  from: null,
  to: null,
  groupId: null,
  shift: "todos",
  animalId: null,
  onlyComparable: false,
};

export const PRESET_SIZE: Partial<Record<PeriodPreset, number>> = { ultimo: 1, "3c": 3, "6c": 6 };

/** Medição individual com o contexto do Controle e a Lotação da data. */
export interface ReportRecord {
  id: string;
  sessionId: string;
  date: ISODate;
  shift: MilkingShift;
  groupId: string;
  groupName: string;
  animalId: string;
  animalName: string;
  animalTag: string | null;
  liters: number;
  sessionStatus: MilkControlSession["status"];
  origin: MilkControlSession["origin"];
  /** Lote da Lotação do Animal na data; null quando não há Lotação registrada. */
  assignedGroupId: string | null;
}

export interface Range {
  start: ISODate;
  end: ISODate;
}

export interface SessionSummary {
  session: MilkControlSession;
  groupName: string;
  records: ReportRecord[];
  sum: number | null;
  mean: number | null;
  min: number | null;
  max: number | null;
  /** Animais com Lotação no Lote na data (lista esperada). */
  expectedAnimalIds: string[];
  /** Esperados sem Medição (vazio enquanto o Controle está em andamento). */
  missingAnimalIds: string[];
  /** Medições de Animais sem nenhuma Lotação na data. */
  noAssignment: ReportRecord[];
  /** Medições de Animais com Lotação em outro Lote na data. */
  otherGroup: ReportRecord[];
}

export interface AnimalDay {
  date: ISODate;
  groupId: string;
  expectedShifts: MilkingShift[];
  values: Partial<Record<MilkingShift, number>>;
  complete: boolean;
  /** Valor comparável: Litros/dia completo ou, com filtro de Turno, a ordenha do Turno. */
  value: number | null;
  gap: string | null;
}

export interface AnimalSignal {
  groupId: string;
  targetDate: ISODate;
  value: number;
  referenceDates: ISODate[];
  reference: number;
  delta: number;
  /** Movimento típico do Lote (mediana das variações) no mesmo intervalo. */
  groupTypical: number;
  /** delta − groupTypical: o quanto o Animal se afastou do Lote. */
  relative: number;
  ratio: number;
  notable: boolean;
}

export interface AnimalRow {
  animalId: string;
  name: string;
  tag: string | null;
  status: "ativo" | "arquivado";
  groupNames: string[];
  primaryGroupId: string;
  currentGroupName: string | null;
  records: ReportRecord[];
  measuredDays: number;
  /** Datas de Controle em que o Animal era esperado (Lotação) ou foi medido. */
  relevantDays: number;
  coverage: number;
  days: AnimalDay[];
  comparableValues: number;
  /** Média dos valores comparáveis do período. */
  mean: number | null;
  meanPerMilking: number | null;
  last: { date: ISODate; value: number } | null;
  signal: AnimalSignal | null;
  /** Datas comparadas com a mediana do Lote e quantas ficaram abaixo/acima. */
  consistency: { compared: number; below: number; above: number };
  firstEverDate: ISODate | null;
  startedInPeriod: boolean;
  sparse: boolean;
}

export type OutlierReason = "distante_da_mediana" | "zero_registrado" | "turnos_desproporcionais";

export interface Outlier {
  id: string;
  record: ReportRecord;
  reason: OutlierReason;
  reference: number | null;
  referenceCount: number;
  deviation: number;
  /** Para turnos desproporcionais: litros de manhã e tarde do dia. */
  pair?: { manha: number; tarde: number; typicalRatio: number };
}

export interface IncompleteControl {
  date: ISODate;
  groupId: string;
  groupName: string;
  missingShifts: MilkingShift[];
}

export interface TrendPoint {
  date: ISODate;
  manha: number | null;
  tarde: number | null;
  unica: number | null;
  n: Partial<Record<MilkingShift, number>>;
  byGroup: Record<string, number | null>;
  nByGroup: Record<string, number>;
}

export type Direction = "estavel" | "subiu" | "caiu";

export interface GroupStep {
  previousDate: ISODate;
  targetDate: ISODate;
  /** Datas entre as duas com Controle, mas sem valor comparável (ex.: faltou a tarde). */
  skippedDates: ISODate[];
  pairs: number;
  previousMean: number;
  targetMean: number;
  delta: number;
  ratio: number;
  direction: Direction;
}

export interface Distribution {
  n: number;
  min: number;
  p25: number;
  median: number;
  p75: number;
  max: number;
}

export interface GroupRow {
  groupId: string;
  name: string;
  milkingsPerDay: 1 | 2;
  /** Unidade do valor comparável deste relatório. */
  unit: "L/dia" | "L/ordenha";
  sessions: number;
  controlDays: number;
  measurements: number;
  animals: number;
  byShift: Partial<Record<MilkingShift, { n: number; mean: number | null; sessions: number }>>;
  expected: number;
  expectedMeasured: number;
  coverage: number | null;
  sessionsWithoutList: number;
  mean: number | null;
  comparableValues: number;
  /** Último Controle do período × Controle anterior, mesmos Animais. */
  step: GroupStep | null;
  /** Último Controle do período: medidos e esperados. */
  lastControl: { date: ISODate; measured: number; complete: number; expected: number } | null;
  distribution: Distribution | null;
  alwaysBelow: AnimalRow[];
  alwaysAbove: AnimalRow[];
  signals: AnimalRow[];
  signalThreshold: number;
}

export interface PeriodFacet {
  preset: PeriodPreset;
  dates: number;
  range: Range | null;
  /** Igual a um atalho menor: não vale mostrar. */
  redundant: boolean;
}

export interface Facets {
  periods: PeriodFacet[];
  groups: { id: string; name: string; milkingsPerDay: 1 | 2; animals: number; sessions: number }[];
  shifts: { shift: MilkingShift; sessions: number; available: boolean }[];
  animals: { id: string; name: string; tag: string | null; groupName: string | null; measuredDays: number; status: "ativo" | "arquivado" }[];
}

export interface Report {
  range: Range;
  /** Datas de Controle de todo o histórico no escopo de Lote/Turno. */
  allControlDates: ISODate[];
  lastControlDate: ISODate | null;
  firstControlDate: ISODate | null;
  unit: "L/dia" | "L/ordenha";
  sessions: SessionSummary[];
  records: ReportRecord[];
  controlDays: ISODate[];
  totals: {
    sessions: number;
    measurements: number;
    animals: number;
    meanPerMilking: number | null;
    byShift: Record<MilkingShift, { n: number; mean: number | null; sessions: number }>;
    expected: number;
    expectedMeasured: number;
    coverage: number | null;
    sessionsWithoutList: number;
    sessionsInProgress: number;
    noAssignment: number;
    otherGroup: number;
    completeAnimalDays: number;
    incompleteAnimalDays: number;
  };
  trend: TrendPoint[];
  groups: GroupRow[];
  animals: AnimalRow[];
  signals: AnimalRow[];
  outliers: Outlier[];
  incompleteControls: IncompleteControl[];
  startedAnimals: AnimalRow[];
  sparseAnimals: AnimalRow[];
  unmeasuredAnimals: { animalId: string; name: string; groupName: string; lastExpectedDate: ISODate }[];
  /** Animal filtrado sem Medição nos filtros atuais. */
  selectedAnimalWithoutData: { name: string } | null;
}

// ---------- Utilidades ----------

export const round1 = (value: number) => Math.round(value * 10) / 10;

export function mean(values: number[]): number | null {
  if (values.length === 0) return null;
  return values.reduce((acc, v) => acc + v, 0) / values.length;
}

export function median(values: number[]): number | null {
  if (values.length === 0) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

/** Quantil por interpolação linear (q entre 0 e 1). */
export function quantile(values: number[], q: number): number | null {
  if (values.length === 0) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const pos = (sorted.length - 1) * q;
  const lo = Math.floor(pos);
  const hi = Math.ceil(pos);
  return sorted[lo] + (sorted[hi] - sorted[lo]) * (pos - lo);
}

function sum(values: number[]): number | null {
  return values.length ? round1(values.reduce((acc, v) => acc + v, 0)) : null;
}

export function direction(ratio: number): Direction {
  return Math.abs(ratio) < STABLE_RATIO ? "estavel" : ratio > 0 ? "subiu" : "caiu";
}

const byShiftOrder = (a: MilkingShift, b: MilkingShift) => SHIFT_ORDER.indexOf(a) - SHIFT_ORDER.indexOf(b);
const byName = (a: { name: string }, b: { name: string }) => a.name.localeCompare(b.name, "pt-BR", { numeric: true });

function assignedGroupAt(state: FarmState, animalId: string, date: ISODate): string | null {
  const assignment = state.assignments.find(
    (a) => a.animalId === animalId && a.start <= date && (a.end === null || a.end >= date)
  );
  return assignment?.groupId ?? null;
}

const tagOf = (animal: { name: string; tag?: string }) =>
  animal.tag && !animal.name.includes(animal.tag) ? animal.tag : null;

// ---------- Registros ----------

/** Junta cada Medição ao Controle, Lote, Animal e Lotação da data. */
export function buildRecords(state: FarmState): ReportRecord[] {
  const sessions = new Map(state.sessions.map((s) => [s.id, s]));
  const groups = new Map(state.groups.map((g) => [g.id, g]));
  const animals = new Map(state.animals.map((a) => [a.id, a]));
  const out: ReportRecord[] = [];
  for (const m of state.measurements as IndividualMilkMeasurement[]) {
    const session = sessions.get(m.sessionId);
    const animal = animals.get(m.animalId);
    if (!session || !animal) continue;
    out.push({
      id: m.id,
      sessionId: session.id,
      date: session.date,
      shift: session.shift,
      groupId: session.groupId,
      groupName: groups.get(session.groupId)?.name ?? "Lote removido",
      animalId: animal.id,
      animalName: animal.name,
      animalTag: tagOf(animal),
      liters: m.liters,
      sessionStatus: session.status,
      origin: session.origin,
      assignedGroupId: assignedGroupAt(state, animal.id, session.date),
    });
  }
  return out.sort(
    (a, b) =>
      b.date.localeCompare(a.date) ||
      a.groupName.localeCompare(b.groupName, "pt-BR") ||
      byShiftOrder(a.shift, b.shift) ||
      a.animalName.localeCompare(b.animalName, "pt-BR", { numeric: true })
  );
}

// ---------- Período ----------

function scopedSessions(state: FarmState, groupId: string | null, shift: ShiftFilter) {
  return state.sessions.filter(
    (s) => (groupId === null || s.groupId === groupId) && (shift === "todos" || s.shift === shift)
  );
}

function rangeForPreset(dates: ISODate[], preset: PeriodPreset, from: ISODate | null, to: ISODate | null, fallback: ISODate): Range {
  const last = dates[dates.length - 1] ?? fallback;
  const first = dates[0] ?? fallback;
  const size = PRESET_SIZE[preset];
  if (size) return { start: dates[Math.max(0, dates.length - size)] ?? last, end: last };
  if (preset === "tudo") return { start: first, end: last };
  const start = from ?? first;
  const end = to ?? last;
  return start <= end ? { start, end } : { start: end, end: start };
}

/**
 * Período do filtro. Os atalhos contam Controles (datas com Controle no escopo
 * de Lote e Turno), não dias corridos: Controles são semanais ou irregulares,
 * e "4 semanas" sem registro recente seria vazio. A UI mostra as datas exatas.
 */
export function resolveRange(state: FarmState, filters: ReportFilters, fallbackToday: ISODate): Range {
  const dates = [...new Set(scopedSessions(state, filters.groupId, filters.shift).map((s) => s.date))].sort();
  return rangeForPreset(dates, filters.preset, filters.from, filters.to, fallbackToday);
}

// ---------- Facetas dos filtros ----------

/** Contagens que orientam os filtros: o que existe em cada opção, antes de tocar. */
export function buildFacets(state: FarmState, filters: ReportFilters, todayIso: ISODate): Facets {
  const scoped = scopedSessions(state, filters.groupId, filters.shift);
  const dates = [...new Set(scoped.map((s) => s.date))].sort();
  const periods: PeriodFacet[] = [];
  const seen = new Set<string>();
  for (const preset of ["ultimo", "3c", "6c", "tudo"] as PeriodPreset[]) {
    const range = dates.length ? rangeForPreset(dates, preset, null, null, todayIso) : null;
    const count = range ? dates.filter((d) => d >= range.start && d <= range.end).length : 0;
    const key = range ? `${range.start}|${range.end}` : "vazio";
    periods.push({ preset, dates: count, range, redundant: seen.has(key) });
    seen.add(key);
  }
  periods.push({ preset: "personalizado", dates: 0, range: null, redundant: false });

  const range = resolveRange(state, filters, todayIso);
  const inRange = (d: ISODate) => d >= range.start && d <= range.end;
  const sessionById = new Map(state.sessions.map((s) => [s.id, s]));
  const measuredByGroup = new Map<string, Set<string>>();
  const measuredDaysByAnimal = new Map<string, Set<ISODate>>();
  for (const m of state.measurements) {
    const s = sessionById.get(m.sessionId);
    if (!s || !inRange(s.date)) continue;
    // Lote ignora o Turno escolhido: trocar de Lote reajusta o Turno, não bloqueia.
    if (!measuredByGroup.has(s.groupId)) measuredByGroup.set(s.groupId, new Set());
    measuredByGroup.get(s.groupId)!.add(m.animalId);
    if ((filters.groupId === null || s.groupId === filters.groupId) && (filters.shift === "todos" || s.shift === filters.shift)) {
      if (!measuredDaysByAnimal.has(m.animalId)) measuredDaysByAnimal.set(m.animalId, new Set());
      measuredDaysByAnimal.get(m.animalId)!.add(s.date);
    }
  }
  const groups = state.groups
    .filter((g) => state.sessions.some((s) => s.groupId === g.id))
    .map((g) => ({
      id: g.id,
      name: g.name,
      milkingsPerDay: g.milkingsPerDay,
      animals: measuredByGroup.get(g.id)?.size ?? 0,
      sessions: state.sessions.filter((s) => s.groupId === g.id && inRange(s.date)).length,
    }));
  const shiftScope = state.sessions.filter((s) => filters.groupId === null || s.groupId === filters.groupId);
  const shifts = SHIFT_ORDER.map((shift) => ({
    shift,
    sessions: shiftScope.filter((s) => s.shift === shift && inRange(s.date)).length,
    available: shiftScope.some((s) => s.shift === shift),
  }));
  const groupNames = new Map(state.groups.map((g) => [g.id, g.name]));
  const animals = state.animals
    .map((a) => {
      const open = state.assignments.find((x) => x.animalId === a.id && x.end === null);
      return {
        id: a.id,
        name: a.name,
        tag: tagOf(a),
        groupName: open ? groupNames.get(open.groupId) ?? null : null,
        measuredDays: measuredDaysByAnimal.get(a.id)?.size ?? 0,
        status: a.status,
      };
    })
    .sort((a, b) => (b.measuredDays > 0 ? 1 : 0) - (a.measuredDays > 0 ? 1 : 0) || byName(a, b));
  return { periods, groups, shifts, animals };
}

// ---------- Relatório ----------

export function buildReport(state: FarmState, filters: ReportFilters, todayIso: ISODate): Report {
  const range = resolveRange(state, filters, todayIso);
  const inRange = (d: ISODate) => d >= range.start && d <= range.end;
  const groups = new Map(state.groups.map((g) => [g.id, g]));
  const animalsById = new Map(state.animals.map((a) => [a.id, a]));
  const shiftFiltered = filters.shift !== "todos";
  const unit: Report["unit"] = shiftFiltered ? "L/ordenha" : "L/dia";
  const allRecords = buildRecords(state);

  const firstEver = new Map<string, ISODate>();
  for (const r of allRecords) {
    const prev = firstEver.get(r.animalId);
    if (!prev || r.date < prev) firstEver.set(r.animalId, r.date);
  }

  // 1) Escopo de Lote/Turno em todo o histórico (referências) e no período.
  const scopedAll = scopedSessions(state, filters.groupId, filters.shift);
  const allControlDates = [...new Set(scopedAll.map((s) => s.date))].sort();
  const scopedIds = new Set(scopedAll.map((s) => s.id));
  const historyRecords = allRecords.filter((r) => scopedIds.has(r.sessionId));
  const sessions = scopedAll.filter((s) => inRange(s.date));

  // 2) Dias por Animal em todo o histórico do escopo.
  const shiftsByDateGroup = new Map<string, MilkingShift[]>();
  for (const s of state.sessions) {
    const key = `${s.date}|${s.groupId}`;
    shiftsByDateGroup.set(key, [...(shiftsByDateGroup.get(key) ?? []), s.shift]);
  }
  const daysByAnimal = new Map<string, AnimalDay[]>();
  {
    const byKey = new Map<string, ReportRecord[]>();
    for (const r of historyRecords) {
      const key = `${r.animalId}|${r.date}|${r.groupId}`;
      byKey.set(key, [...(byKey.get(key) ?? []), r]);
    }
    for (const [key, rows] of byKey) {
      const [animalId, date, groupId] = key.split("|");
      const group = groups.get(groupId);
      const expectedShifts: MilkingShift[] = shiftFiltered
        ? [filters.shift as MilkingShift]
        : group?.milkingsPerDay === 2
          ? ["manha", "tarde"]
          : ["unica"];
      const values: Partial<Record<MilkingShift, number>> = {};
      for (const r of rows) values[r.shift] = round1((values[r.shift] ?? 0) + r.liters);
      const missing = expectedShifts.filter((shift) => values[shift] === undefined);
      const complete = missing.length === 0;
      const registered = shiftsByDateGroup.get(`${date}|${groupId}`) ?? [];
      const gap = complete
        ? null
        : missing
            .map((shift) =>
              registered.includes(shift)
                ? `sem Medição na ${SHIFT_NAME[shift].toLowerCase()}`
                : `Controle da ${SHIFT_NAME[shift].toLowerCase()} não registrado`
            )
            .join(" · ");
      const total = expectedShifts.reduce((acc, shift) => acc + (values[shift] ?? 0), 0);
      const day: AnimalDay = { date, groupId, expectedShifts, values, complete, value: complete ? round1(total) : null, gap };
      daysByAnimal.set(animalId, [...(daysByAnimal.get(animalId) ?? []), day]);
    }
    for (const days of daysByAnimal.values()) days.sort((a, b) => a.date.localeCompare(b.date));
  }
  const comparableInRange = (animalId: string) =>
    (daysByAnimal.get(animalId) ?? []).filter((d) => inRange(d.date) && d.value !== null).length;

  // 3) Animais elegíveis (filtro de Animal e de valores suficientes).
  const isEligible = (animalId: string) =>
    (filters.animalId === null || animalId === filters.animalId) &&
    (!filters.onlyComparable || comparableInRange(animalId) >= MIN_VALUES_FOR_COMPARISON);
  const records = historyRecords.filter((r) => inRange(r.date) && isEligible(r.animalId));
  const animalFilterActive = filters.animalId !== null || filters.onlyComparable;

  // 4) Sessões com lista esperada pela Lotação.
  const recordsBySession = new Map<string, ReportRecord[]>();
  for (const r of records) recordsBySession.set(r.sessionId, [...(recordsBySession.get(r.sessionId) ?? []), r]);
  const sessionSummaries: SessionSummary[] = sessions
    .map((session) => {
      const rows = recordsBySession.get(session.id) ?? [];
      const expectedAnimalIds = state.animals
        .filter((a) => assignedGroupAt(state, a.id, session.date) === session.groupId && isEligible(a.id))
        .map((a) => a.id);
      const measured = new Set(rows.map((r) => r.animalId));
      const values = rows.map((r) => r.liters);
      return {
        session,
        groupName: groups.get(session.groupId)?.name ?? "Lote removido",
        records: rows,
        sum: sum(values),
        mean: mean(values),
        min: values.length ? Math.min(...values) : null,
        max: values.length ? Math.max(...values) : null,
        expectedAnimalIds,
        missingAnimalIds: session.status === "concluido" ? expectedAnimalIds.filter((id) => !measured.has(id)) : [],
        noAssignment: rows.filter((r) => r.assignedGroupId === null),
        otherGroup: rows.filter((r) => r.assignedGroupId !== null && r.assignedGroupId !== session.groupId),
      };
    })
    .filter((s) => !animalFilterActive || s.records.length > 0 || s.expectedAnimalIds.length > 0)
    .sort(
      (a, b) =>
        b.session.date.localeCompare(a.session.date) ||
        a.groupName.localeCompare(b.groupName, "pt-BR") ||
        byShiftOrder(a.session.shift, b.session.shift)
    );
  const controlDays = [...new Set(sessionSummaries.map((s) => s.session.date))].sort();
  const covered = sessionSummaries.filter((s) => s.expectedAnimalIds.length > 0 && s.session.status === "concluido");

  // 5) Linhas por Animal.
  const recordsByAnimal = new Map<string, ReportRecord[]>();
  for (const r of records) recordsByAnimal.set(r.animalId, [...(recordsByAnimal.get(r.animalId) ?? []), r]);
  const currentGroupName = (animalId: string) => {
    const open = state.assignments.find((a) => a.animalId === animalId && a.end === null);
    return open ? groups.get(open.groupId)?.name ?? null : null;
  };
  const firstScopedDate = allControlDates[0] ?? null;
  const animals: AnimalRow[] = [...recordsByAnimal.entries()].map(([animalId, rows]) => {
    const animal = animalsById.get(animalId)!;
    const days = (daysByAnimal.get(animalId) ?? []).filter((d) => inRange(d.date));
    const measuredDates = new Set(rows.map((r) => r.date));
    const relevant = new Set(measuredDates);
    for (const s of sessionSummaries) if (s.expectedAnimalIds.includes(animalId)) relevant.add(s.session.date);
    const series = days.filter((d) => d.value !== null);
    const lastDay = series[series.length - 1] ?? null;
    const firstEverDate = firstEver.get(animalId) ?? null;
    return {
      animalId,
      name: animal.name,
      tag: tagOf(animal),
      status: animal.status,
      groupNames: [...new Set(rows.map((r) => r.groupName))].sort(),
      primaryGroupId: rows[0].groupId, // registros vêm do mais recente para o mais antigo
      currentGroupName: currentGroupName(animalId),
      records: rows,
      measuredDays: measuredDates.size,
      relevantDays: relevant.size,
      coverage: relevant.size ? measuredDates.size / relevant.size : 0,
      days,
      comparableValues: series.length,
      mean: mean(series.map((d) => d.value!)),
      meanPerMilking: mean(rows.map((r) => r.liters)),
      last: lastDay ? { date: lastDay.date, value: lastDay.value! } : null,
      signal: null,
      consistency: { compared: 0, below: 0, above: 0 },
      firstEverDate,
      startedInPeriod: firstEverDate !== null && firstScopedDate !== null && firstEverDate > firstScopedDate && inRange(firstEverDate),
      sparse: series.length < MIN_VALUES_FOR_COMPARISON,
    };
  });
  animals.sort(byName);
  const animalRowById = new Map(animals.map((a) => [a.animalId, a]));

  // 6) Totais.
  const byShift = Object.fromEntries(
    SHIFT_ORDER.map((shift) => {
      const rows = records.filter((r) => r.shift === shift);
      return [shift, { n: rows.length, mean: mean(rows.map((r) => r.liters)), sessions: sessionSummaries.filter((s) => s.session.shift === shift).length }];
    })
  ) as Report["totals"]["byShift"];
  const expected = covered.reduce((acc, s) => acc + s.expectedAnimalIds.length, 0);
  const expectedMeasured = covered.reduce((acc, s) => acc + s.expectedAnimalIds.length - s.missingAnimalIds.length, 0);
  const allDays = animals.flatMap((a) => a.days);

  // 7) Tendência por data: Turnos e, por Lote, o valor comparável médio.
  const trend: TrendPoint[] = controlDays.map((date) => {
    const point: TrendPoint = { date, manha: null, tarde: null, unica: null, n: {}, byGroup: {}, nByGroup: {} };
    for (const shift of SHIFT_ORDER) {
      const values = records.filter((r) => r.date === date && r.shift === shift).map((r) => r.liters);
      if (values.length) {
        point[shift] = round1(mean(values)!);
        point.n[shift] = values.length;
      }
    }
    for (const g of state.groups) {
      const values = allDays.filter((d) => d.date === date && d.groupId === g.id && d.value !== null).map((d) => d.value!);
      if (values.length) {
        point.byGroup[g.id] = round1(mean(values)!);
        point.nByGroup[g.id] = values.length;
      }
    }
    return point;
  });

  // 8) Lotes: passo do último Controle, sinais ajustados ao Lote, distribuição e consistência.
  const historyValue = (animalId: string, groupId: string, date: ISODate) =>
    daysByAnimal.get(animalId)?.find((d) => d.date === date && d.groupId === groupId)?.value ?? null;
  const groupRows: GroupRow[] = state.groups
    .filter((g) => filters.groupId === null || g.id === filters.groupId)
    .map((g) => {
      const gs = sessionSummaries.filter((s) => s.session.groupId === g.id);
      const gr = records.filter((r) => r.groupId === g.id);
      const gCovered = covered.filter((s) => s.session.groupId === g.id);
      const gExpected = gCovered.reduce((acc, s) => acc + s.expectedAnimalIds.length, 0);
      const gMeasured = gCovered.reduce((acc, s) => acc + s.expectedAnimalIds.length - s.missingAnimalIds.length, 0);
      const gValues = allDays.filter((d) => d.groupId === g.id && d.value !== null).map((d) => d.value!);
      const shifts = SHIFT_ORDER.filter((shift) => gs.some((s) => s.session.shift === shift));

      // Datas do Lote com valor comparável em todo o histórico (de Animais elegíveis).
      const eligibleIds = [...daysByAnimal.keys()].filter(isEligible);
      const valueDates = [...new Set(eligibleIds.flatMap((id) => (daysByAnimal.get(id) ?? []).filter((d) => d.groupId === g.id && d.value !== null).map((d) => d.date)))].sort();
      const targetDate = [...valueDates].reverse().find(inRange) ?? null;
      const previousDate = targetDate ? [...valueDates].reverse().find((d) => d < targetDate) ?? null : null;

      let step: GroupStep | null = null;
      if (targetDate && previousDate) {
        const pairs = eligibleIds
          .map((id) => [historyValue(id, g.id, previousDate), historyValue(id, g.id, targetDate)])
          .filter((p): p is [number, number] => p[0] !== null && p[1] !== null);
        if (pairs.length) {
          const previousMean = mean(pairs.map((p) => p[0]))!;
          const targetMean = mean(pairs.map((p) => p[1]))!;
          const delta = targetMean - previousMean;
          const ratio = previousMean > 0 ? delta / previousMean : 0;
          step = {
            previousDate,
            targetDate,
            skippedDates: [...new Set(state.sessions.filter((s) => s.groupId === g.id && s.date > previousDate && s.date < targetDate).map((s) => s.date))].sort(),
            pairs: pairs.length,
            previousMean: round1(previousMean),
            targetMean: round1(targetMean),
            delta: round1(delta),
            ratio,
            direction: direction(ratio),
          };
        }
      }

      const lastSessions = targetDate ? gs.filter((s) => s.session.date === targetDate) : [];
      const lastControl = lastSessions.length
        ? {
            date: targetDate!,
            measured: new Set(lastSessions.flatMap((s) => s.records.map((r) => r.animalId))).size,
            complete: animals.filter((a) => a.days.some((d) => d.date === targetDate && d.groupId === g.id && d.value !== null)).length,
            expected: new Set(lastSessions.flatMap((s) => s.expectedAnimalIds)).size,
          }
        : null;

      // Sinais: último valor do Animal × mediana dos seus valores nos Controles anteriores do Lote.
      const signalThreshold = !shiftFiltered && g.milkingsPerDay === 2 ? SIGNAL_MIN_LITERS_DAILY_2X : SIGNAL_MIN_LITERS_OTHER;
      const raw: AnimalSignal[] = [];
      const rawIds: string[] = [];
      if (targetDate) {
        const refDates = valueDates.filter((d) => d < targetDate).slice(-SIGNAL_REFERENCE_DATES);
        for (const id of eligibleIds) {
          if (!animalRowById.has(id)) continue;
          const value = historyValue(id, g.id, targetDate);
          if (value === null) continue;
          const refs = refDates.flatMap((d) => {
            const v = historyValue(id, g.id, d);
            return v === null ? [] : [{ d, v }];
          });
          if (refs.length < SIGNAL_MIN_REFERENCE) continue;
          const reference = median(refs.map((r) => r.v))!;
          rawIds.push(id);
          raw.push({ groupId: g.id, targetDate, value, referenceDates: refs.map((r) => r.d), reference: round1(reference), delta: round1(value - reference), groupTypical: 0, relative: 0, ratio: 0, notable: false });
        }
      }
      const typical = raw.length >= 5 ? median(raw.map((s) => s.delta))! : 0;
      for (const s of raw) {
        s.groupTypical = round1(typical);
        s.relative = round1(s.delta - typical);
        s.ratio = s.reference > 0 ? s.relative / s.reference : 0;
        s.notable = Math.abs(s.relative) >= Math.max(signalThreshold, SIGNAL_MIN_RATIO * s.reference);
      }
      // Liga cada sinal ao Animal (Animal só tem sinal no seu Lote mais recente).
      raw.forEach((s, i) => {
        const id = rawIds[i];
        const row = animalRowById.get(id);
        if (row && row.primaryGroupId === g.id) row.signal = s;
      });

      // Consistência: posição do Animal frente à mediana do Lote em cada data do período.
      const periodDates = valueDates.filter(inRange);
      for (const date of periodDates) {
        const dayValues = animals.flatMap((a) => {
          const d = a.days.find((x) => x.date === date && x.groupId === g.id && x.value !== null);
          return d ? [{ a, v: d.value! }] : [];
        });
        if (dayValues.length < 4) continue;
        const m = median(dayValues.map((x) => x.v))!;
        for (const { a, v } of dayValues) {
          if (a.primaryGroupId !== g.id) continue;
          a.consistency.compared += 1;
          if (v < m) a.consistency.below += 1;
          if (v > m) a.consistency.above += 1;
        }
      }
      const members = animals.filter((a) => a.primaryGroupId === g.id);
      const means = members.filter((a) => a.mean !== null).map((a) => a.mean!);
      const distribution: Distribution | null =
        means.length >= 4
          ? {
              n: means.length,
              min: round1(Math.min(...means)),
              p25: round1(quantile(means, 0.25)!),
              median: round1(quantile(means, 0.5)!),
              p75: round1(quantile(means, 0.75)!),
              max: round1(Math.max(...means)),
            }
          : null;
      const consistent = (a: AnimalRow) => a.consistency.compared >= MIN_VALUES_FOR_COMPARISON;

      return {
        groupId: g.id,
        name: g.name,
        milkingsPerDay: g.milkingsPerDay,
        unit,
        sessions: gs.length,
        controlDays: new Set(gs.map((s) => s.session.date)).size,
        measurements: gr.length,
        animals: new Set(gr.map((r) => r.animalId)).size,
        byShift: Object.fromEntries(
          shifts.map((shift) => {
            const values = gr.filter((r) => r.shift === shift).map((r) => r.liters);
            return [shift, { n: values.length, mean: mean(values), sessions: gs.filter((s) => s.session.shift === shift).length }];
          })
        ),
        expected: gExpected,
        expectedMeasured: gMeasured,
        coverage: gExpected ? gMeasured / gExpected : null,
        sessionsWithoutList: gs.filter((s) => s.expectedAnimalIds.length === 0).length,
        mean: mean(gValues),
        comparableValues: gValues.length,
        step,
        lastControl,
        distribution,
        alwaysBelow: members.filter((a) => consistent(a) && a.consistency.below === a.consistency.compared).sort((a, b) => (a.mean ?? 0) - (b.mean ?? 0)),
        alwaysAbove: members.filter((a) => consistent(a) && a.consistency.above === a.consistency.compared).sort((a, b) => (b.mean ?? 0) - (a.mean ?? 0)),
        signals: [],
        signalThreshold,
      };
    })
    .filter((g) => g.sessions > 0 || filters.groupId !== null);
  for (const g of groupRows) {
    g.signals = animals
      .filter((a) => a.signal?.notable && a.signal.groupId === g.groupId)
      .sort((a, b) => Math.abs(b.signal!.ratio) - Math.abs(a.signal!.ratio));
  }

  // 9) Leituras para conferir (referência no histórico; só leituras do período).
  const outliers: Outlier[] = [];
  const historyByAnimalShift = new Map<string, ReportRecord[]>();
  for (const r of historyRecords) {
    const key = `${r.animalId}|${r.shift}`;
    historyByAnimalShift.set(key, [...(historyByAnimalShift.get(key) ?? []), r]);
  }
  for (const r of records) {
    if (r.liters === 0) {
      outliers.push({ id: r.id, record: r, reason: "zero_registrado", reference: null, referenceCount: 0, deviation: 0 });
      continue;
    }
    const others = (historyByAnimalShift.get(`${r.animalId}|${r.shift}`) ?? []).filter((o) => o.id !== r.id).map((o) => o.liters);
    if (others.length < OUTLIER_MIN_REFERENCE) continue;
    const ref = median(others)!;
    const deviation = r.liters - ref;
    if (Math.abs(deviation) >= Math.max(OUTLIER_MIN_LITERS, OUTLIER_MIN_RATIO * ref)) {
      outliers.push({ id: r.id, record: r, reason: "distante_da_mediana", reference: round1(ref), referenceCount: others.length, deviation: round1(deviation) });
    }
  }
  if (!shiftFiltered) {
    for (const g of state.groups.filter((x) => x.milkingsPerDay === 2)) {
      const historyPairs = [...daysByAnimal.values()].flat().filter((d) => d.groupId === g.id && d.values.manha && d.values.tarde !== undefined);
      if (historyPairs.length < SHIFT_RATIO_MIN_SAMPLE) continue;
      const ratios = historyPairs.map((d) => d.values.tarde! / d.values.manha!);
      const q1 = quantile(ratios, 0.25)!;
      const q3 = quantile(ratios, 0.75)!;
      const iqr = q3 - q1;
      const typicalRatio = median(ratios)!;
      for (const a of animals) {
        for (const d of a.days) {
          if (d.groupId !== g.id || !d.values.manha || d.values.tarde === undefined) continue;
          const ratio = d.values.tarde / d.values.manha;
          const diff = d.values.tarde - d.values.manha;
          if ((ratio < q1 - 1.5 * iqr || ratio > q3 + 1.5 * iqr) && Math.abs(diff) >= SHIFT_RATIO_MIN_LITERS) {
            const rec = a.records.find((r) => r.date === d.date && r.shift === "tarde")!;
            outliers.push({ id: `${rec.id}-turnos`, record: rec, reason: "turnos_desproporcionais", reference: null, referenceCount: historyPairs.length, deviation: round1(diff), pair: { manha: d.values.manha, tarde: d.values.tarde, typicalRatio } });
          }
        }
      }
    }
  }
  outliers.sort((a, b) => b.record.date.localeCompare(a.record.date) || Math.abs(b.deviation) - Math.abs(a.deviation));

  // 10) Controles incompletos: Turno esperado do Lote sem sessão num dia com Controle.
  const incompleteControls: IncompleteControl[] = [];
  const scopedGroups = state.groups.filter((g) => (filters.groupId === null || g.id === filters.groupId) && state.sessions.some((s) => s.groupId === g.id));
  const anyControlDates = [...new Set(state.sessions.filter((s) => inRange(s.date)).map((s) => s.date))].sort().reverse();
  for (const date of anyControlDates) {
    for (const g of scopedGroups) {
      const expectedShifts: MilkingShift[] = g.milkingsPerDay === 2 ? ["manha", "tarde"] : ["unica"];
      const registered = shiftsByDateGroup.get(`${date}|${g.id}`) ?? [];
      const missingShifts = expectedShifts.filter((shift) => !registered.includes(shift) && (filters.shift === "todos" || filters.shift === shift));
      if (missingShifts.length) incompleteControls.push({ date, groupId: g.id, groupName: g.name, missingShifts });
    }
  }

  // 11) Animais ativos esperados (Lotação no Lote do Controle) sem nenhuma Medição.
  const measuredIds = new Set(animals.map((a) => a.animalId));
  const unmeasuredAnimals = filters.onlyComparable
    ? []
    : state.animals
        .filter((a) => a.status === "ativo" && !measuredIds.has(a.id) && (filters.animalId === null || a.id === filters.animalId))
        .flatMap((a) => {
          const expectedIn = covered.find((s) => s.expectedAnimalIds.includes(a.id));
          return expectedIn ? [{ animalId: a.id, name: a.name, groupName: expectedIn.groupName, lastExpectedDate: expectedIn.session.date }] : [];
        })
        .sort(byName);

  const selected = filters.animalId ? animalsById.get(filters.animalId) : null;

  return {
    range,
    allControlDates,
    lastControlDate: allControlDates[allControlDates.length - 1] ?? null,
    firstControlDate: allControlDates[0] ?? null,
    unit,
    sessions: sessionSummaries,
    records,
    controlDays,
    totals: {
      sessions: sessionSummaries.length,
      measurements: records.length,
      animals: animals.length,
      meanPerMilking: mean(records.map((r) => r.liters)),
      byShift,
      expected,
      expectedMeasured,
      coverage: expected ? expectedMeasured / expected : null,
      sessionsWithoutList: sessionSummaries.filter((s) => s.expectedAnimalIds.length === 0).length,
      sessionsInProgress: sessionSummaries.filter((s) => s.session.status === "em_andamento").length,
      noAssignment: sessionSummaries.reduce((acc, s) => acc + s.noAssignment.length, 0),
      otherGroup: sessionSummaries.reduce((acc, s) => acc + s.otherGroup.length, 0),
      completeAnimalDays: allDays.filter((d) => d.value !== null).length,
      incompleteAnimalDays: allDays.filter((d) => d.value === null).length,
    },
    trend,
    groups: groupRows,
    animals,
    signals: groupRows.flatMap((g) => g.signals),
    outliers,
    incompleteControls,
    startedAnimals: animals.filter((a) => a.startedInPeriod),
    sparseAnimals: animals.filter((a) => a.sparse),
    unmeasuredAnimals,
    selectedAnimalWithoutData: selected && !measuredIds.has(selected.id) ? { name: selected.name } : null,
  };
}

// ---------- Exportação ----------

/** CSV dos registros visíveis (separador ";" e vírgula decimal, padrão pt-BR). */
export function recordsToCsv(records: ReportRecord[], groupNameById: Map<string, string>): string {
  const header = ["data", "lote", "turno", "animal", "brinco", "litros", "lotacao_na_data", "status_controle", "origem"];
  const escape = (value: string) => (/[";\n]/.test(value) ? `"${value.replace(/"/g, '""')}"` : value);
  const lines = records.map((r) =>
    [
      r.date,
      r.groupName,
      SHIFT_NAME[r.shift],
      r.animalName,
      r.animalTag ?? "",
      r.liters.toFixed(1).replace(".", ","),
      r.assignedGroupId ? groupNameById.get(r.assignedGroupId) ?? "" : "sem Lotação",
      r.sessionStatus === "concluido" ? "concluído" : "em andamento",
      r.origin,
    ]
      .map((v) => escape(String(v)))
      .join(";")
  );
  return [header.join(";"), ...lines].join("\n");
}
