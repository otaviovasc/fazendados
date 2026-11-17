// Filtros do relatório na URL: compartilháveis, preservados no voltar do navegador.
import { DEFAULT_FILTERS, type PeriodPreset, type ReportFilters, type ShiftFilter } from "./report";

const PRESETS: PeriodPreset[] = ["ultimo", "3c", "6c", "tudo", "personalizado"];
const SHIFTS: ShiftFilter[] = ["todos", "manha", "tarde", "unica"];
const ISO = /^\d{4}-\d{2}-\d{2}$/;

export function filtersFromParams(params: URLSearchParams): ReportFilters {
  const preset = params.get("periodo") as PeriodPreset | null;
  const shift = params.get("turno") as ShiftFilter | null;
  const from = params.get("de");
  const to = params.get("ate");
  return {
    preset: preset && PRESETS.includes(preset) ? preset : DEFAULT_FILTERS.preset,
    from: from && ISO.test(from) ? from : null,
    to: to && ISO.test(to) ? to : null,
    groupId: params.get("lote") || null,
    shift: shift && SHIFTS.includes(shift) ? shift : DEFAULT_FILTERS.shift,
    animalId: params.get("animal") || null,
    onlyComparable: params.get("suficientes") === "1",
  };
}

export function filtersToParams(filters: ReportFilters, base?: URLSearchParams): URLSearchParams {
  const params = new URLSearchParams(base);
  const set = (key: string, value: string | null) => (value ? params.set(key, value) : params.delete(key));
  set("periodo", filters.preset === DEFAULT_FILTERS.preset ? null : filters.preset);
  set("de", filters.preset === "personalizado" ? filters.from : null);
  set("ate", filters.preset === "personalizado" ? filters.to : null);
  set("lote", filters.groupId);
  set("turno", filters.shift === "todos" ? null : filters.shift);
  set("animal", filters.animalId);
  set("suficientes", filters.onlyComparable ? "1" : null);
  return params;
}

/** Quantos filtros além do período estão ativos (o período sempre aparece). */
export function activeFilterCount(filters: ReportFilters): number {
  return [
    filters.groupId !== null,
    filters.shift !== "todos",
    filters.animalId !== null,
    filters.onlyComparable,
  ].filter(Boolean).length;
}
