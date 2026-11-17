import { useMemo, useState, type ReactNode } from "react";
import { Search, SlidersHorizontal, X } from "lucide-react";
import { Button, Sheet, inputCls } from "../../../components/ui";
import { formatDay } from "../../../lib/dates";
import { MIN_VALUES_FOR_COMPARISON, SHIFT_NAME, type Facets, type PeriodPreset, type Range, type ReportFilters } from "./report";
import { activeFilterCount } from "./filters";

const PERIOD_LABEL: Record<PeriodPreset, string> = {
  ultimo: "Último Controle",
  "3c": "Últimos 3 Controles",
  "6c": "Últimos 6 Controles",
  tudo: "Todos os Controles",
  personalizado: "Escolher datas",
};

function Pill({
  active,
  disabled,
  onClick,
  children,
  hint,
}: {
  active: boolean;
  disabled?: boolean;
  onClick: () => void;
  children: ReactNode;
  hint?: string;
}) {
  return (
    <button
      type="button"
      aria-pressed={active}
      disabled={disabled}
      title={hint}
      onClick={onClick}
      className={`shrink-0 rounded-xl px-3.5 min-h-[44px] inline-flex flex-col items-start justify-center text-left text-sm font-medium leading-tight transition disabled:opacity-40 disabled:cursor-not-allowed ${
        active ? "bg-pasture-600 text-white" : "bg-paper-card border border-ink/10 text-ink hover:bg-pasture-100"
      }`}
    >
      {children}
    </button>
  );
}

const Sub = ({ children, active }: { children: ReactNode; active: boolean }) => (
  <span className={`text-[11px] font-normal ${active ? "text-white/80" : "text-ink-faint"}`}>{children}</span>
);

function normalize(text: string) {
  return text.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
}

function AnimalPicker({ facets, value, onChange }: { facets: Facets; value: string | null; onChange: (id: string | null) => void }) {
  const [query, setQuery] = useState("");
  const selected = value ? facets.animals.find((a) => a.id === value) : null;
  const matches = useMemo(() => {
    const q = normalize(query.trim());
    if (!q) return [];
    return facets.animals.filter((a) => normalize(a.name).includes(q) || (a.tag && normalize(a.tag).includes(q))).slice(0, 8);
  }, [facets.animals, query]);

  if (selected) {
    return (
      <div className="flex items-center gap-2 rounded-xl border border-pasture-500 bg-pasture-50 px-3.5 min-h-[44px]">
        <span className="flex-1 min-w-0">
          <span className="font-medium">{selected.name}</span>
          <span className="text-xs text-ink-soft"> · {selected.measuredDays} {selected.measuredDays === 1 ? "dia medido" : "dias medidos"} no período</span>
        </span>
        <button type="button" onClick={() => onChange(null)} aria-label={`Remover filtro do Animal ${selected.name}`} className="p-2.5 -mr-2 text-ink-soft">
          <X size={16} />
        </button>
      </div>
    );
  }
  return (
    <div>
      <div className="relative">
        <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-ink-faint" aria-hidden />
        <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Nome ou brinco" aria-label="Buscar Animal por nome ou brinco" className={`${inputCls} pl-9`} />
      </div>
      {query.trim() !== "" && (
        <ul className="mt-1.5 rounded-xl border border-ink/10 bg-paper-card divide-y divide-ink/5 overflow-hidden" aria-label="Animais encontrados">
          {matches.length === 0 ? (
            <li className="px-3.5 py-3 text-sm text-ink-faint">Nenhum Animal com esse nome ou brinco.</li>
          ) : (
            matches.map((a) => (
              <li key={a.id}>
                <button
                  type="button"
                  onClick={() => {
                    onChange(a.id);
                    setQuery("");
                  }}
                  className={`w-full text-left px-3.5 min-h-[44px] py-2 hover:bg-pasture-50 ${a.measuredDays === 0 ? "opacity-60" : ""}`}
                >
                  <span className="text-sm font-medium">{a.name}</span>
                  {a.tag && <span className="text-xs text-ink-faint"> · brinco {a.tag}</span>}
                  <span className="block text-xs text-ink-soft">
                    {a.groupName ?? "sem Lotação aberta"} ·{" "}
                    {a.measuredDays === 0 ? "sem Medição no período" : `${a.measuredDays} ${a.measuredDays === 1 ? "dia medido" : "dias medidos"}`}
                    {a.status === "arquivado" && " · arquivado"}
                  </span>
                </button>
              </li>
            ))
          )}
        </ul>
      )}
    </div>
  );
}

function PeriodFields({ facets, filters, range, onChange }: { facets: Facets; filters: ReportFilters; range: Range; onChange: (next: Partial<ReportFilters>) => void }) {
  return (
    <fieldset>
      <legend className="text-xs font-medium text-ink-soft mb-1.5">Período (conta Controles, não dias corridos)</legend>
      <div className="flex flex-wrap gap-2">
        {facets.periods
          .filter((p) => !p.redundant || p.preset === filters.preset)
          .map((p) => {
            const active = filters.preset === p.preset;
            return (
              <Pill
                key={p.preset}
                active={active}
                disabled={p.preset !== "personalizado" && p.dates === 0}
                onClick={() =>
                  onChange(
                    p.preset === "personalizado"
                      ? { preset: p.preset, from: filters.from ?? range.start, to: filters.to ?? range.end }
                      : { preset: p.preset }
                  )
                }
              >
                {PERIOD_LABEL[p.preset]}
                {p.range && (
                  <Sub active={active}>
                    {p.dates === 1 ? formatDay(p.range.start) : `${p.dates} datas · ${formatDay(p.range.start)}–${formatDay(p.range.end)}`}
                  </Sub>
                )}
              </Pill>
            );
          })}
      </div>
      {filters.preset === "personalizado" && (
        <div className="grid grid-cols-2 gap-2 max-w-md mt-2">
          <label>
            <span className="block text-xs font-medium text-ink-soft mb-1">De</span>
            <input type="date" className={inputCls} value={filters.from ?? ""} onChange={(e) => onChange({ from: e.target.value || null })} />
          </label>
          <label>
            <span className="block text-xs font-medium text-ink-soft mb-1">Até</span>
            <input type="date" className={inputCls} value={filters.to ?? ""} onChange={(e) => onChange({ to: e.target.value || null })} />
          </label>
        </div>
      )}
    </fieldset>
  );
}

function FilterFields({ facets, filters, range, onChange }: { facets: Facets; filters: ReportFilters; range: Range; onChange: (next: Partial<ReportFilters>) => void }) {
  return (
    <div className="space-y-4">
      <PeriodFields facets={facets} filters={filters} range={range} onChange={onChange} />
      <div className="grid gap-4 md:grid-cols-2">
        <fieldset>
          <legend className="text-xs font-medium text-ink-soft mb-1.5">Lote</legend>
          <div className="flex flex-wrap gap-2">
            <Pill active={filters.groupId === null} onClick={() => onChange({ groupId: null })}>
              Todos os Lotes
            </Pill>
            {facets.groups.map((g) => {
              const active = filters.groupId === g.id;
              return (
                <Pill
                  key={g.id}
                  active={active}
                  disabled={g.sessions === 0 && !active}
                  onClick={() => onChange({ groupId: g.id })}
                  hint={g.sessions === 0 ? "Sem Controle neste período" : undefined}
                >
                  {g.name}
                  <Sub active={active}>{g.milkingsPerDay}×/dia · {g.animals} Animais</Sub>
                </Pill>
              );
            })}
          </div>
        </fieldset>
        <fieldset>
          <legend className="text-xs font-medium text-ink-soft mb-1.5">Turno</legend>
          <div className="flex flex-wrap gap-2">
            <Pill active={filters.shift === "todos"} onClick={() => onChange({ shift: "todos" })}>
              Dia inteiro
              <Sub active={filters.shift === "todos"}>Litros/dia</Sub>
            </Pill>
            {facets.shifts
              .filter((s) => s.available)
              .map((s) => {
                const active = filters.shift === s.shift;
                return (
                  <Pill key={s.shift} active={active} disabled={s.sessions === 0 && !active} onClick={() => onChange({ shift: s.shift })}>
                    {SHIFT_NAME[s.shift]}
                    <Sub active={active}>{s.sessions} {s.sessions === 1 ? "sessão" : "sessões"}</Sub>
                  </Pill>
                );
              })}
          </div>
        </fieldset>
      </div>
      <div className="grid gap-4 md:grid-cols-2">
        <div>
          <p className="text-xs font-medium text-ink-soft mb-1.5">Animal</p>
          <AnimalPicker facets={facets} value={filters.animalId} onChange={(animalId) => onChange({ animalId })} />
        </div>
        <label className="flex items-start gap-3 min-h-[44px] cursor-pointer md:pt-6">
          <input
            type="checkbox"
            checked={filters.onlyComparable}
            onChange={(e) => onChange({ onlyComparable: e.target.checked })}
            className="mt-1 size-5 accent-[rgb(var(--pasture-600))]"
          />
          <span>
            <span className="block text-sm font-medium">Somente Animais com dados para comparar</span>
            <span className="block text-xs text-ink-soft">
              {MIN_VALUES_FOR_COMPARISON}+ {filters.shift === "todos" ? "dias completos (todas as ordenhas medidas)" : "Medições neste Turno"} no período.
            </span>
          </span>
        </label>
      </div>
    </div>
  );
}

/** Texto curto do recorte atual, sempre visível (inclusive o período). */
export function scopeLabel(facets: Facets, filters: ReportFilters, range: Range): string {
  const parts = [range.start === range.end ? formatDay(range.start) : `${formatDay(range.start)}–${formatDay(range.end)}`];
  const group = facets.groups.find((g) => g.id === filters.groupId);
  parts.push(group ? group.name : "Todos os Lotes");
  parts.push(filters.shift === "todos" ? "dia inteiro" : SHIFT_NAME[filters.shift]);
  const animal = facets.animals.find((a) => a.id === filters.animalId);
  if (animal) parts.push(animal.name);
  if (filters.onlyComparable) parts.push(`${MIN_VALUES_FOR_COMPARISON}+ valores`);
  return parts.join(" · ");
}

export function Filtros({
  facets,
  filters,
  range,
  resultLabel,
  onChange,
  onClear,
  sheetOpen,
  onSheetOpenChange,
}: {
  facets: Facets;
  filters: ReportFilters;
  range: Range;
  resultLabel: string;
  onChange: (next: Partial<ReportFilters>) => void;
  onClear: () => void;
  sheetOpen: boolean;
  onSheetOpenChange: (open: boolean) => void;
}) {
  const count = activeFilterCount(filters);
  const group = facets.groups.find((g) => g.id === filters.groupId);
  const animal = facets.animals.find((a) => a.id === filters.animalId);

  const chips: { key: string; label: string; clear: () => void }[] = [];
  if (group) chips.push({ key: "lote", label: `Lote: ${group.name}`, clear: () => onChange({ groupId: null }) });
  if (filters.shift !== "todos") chips.push({ key: "turno", label: `Turno: ${SHIFT_NAME[filters.shift]}`, clear: () => onChange({ shift: "todos" }) });
  if (animal) chips.push({ key: "animal", label: `Animal: ${animal.name}`, clear: () => onChange({ animalId: null }) });
  if (filters.onlyComparable) chips.push({ key: "suf", label: "Com dados para comparar", clear: () => onChange({ onlyComparable: false }) });

  return (
    <>
      <div className="hidden md:block rounded-2xl border border-ink/5 bg-paper-card p-4">
        <div className="flex items-center gap-2 mb-3">
          <SlidersHorizontal size={16} className="text-pasture-600" />
          <p className="text-sm font-semibold">Recorte do relatório</p>
          <p className="text-xs text-ink-faint ml-auto">{resultLabel}</p>
        </div>
        <FilterFields facets={facets} filters={filters} range={range} onChange={onChange} />
      </div>

      {chips.length > 0 && (
        <div className="flex flex-wrap items-center gap-2" aria-label="Filtros ativos">
          {chips.map((c) => (
            <span key={c.key} className="inline-flex items-center gap-0.5 rounded-full bg-pasture-100 text-pasture-700 pl-3 text-xs font-medium min-h-[40px]">
              {c.label}
              <button type="button" onClick={c.clear} aria-label={`Remover filtro ${c.label}`} className="size-10 inline-flex items-center justify-center rounded-full hover:bg-pasture-200">
                <X size={14} />
              </button>
            </span>
          ))}
          {count > 1 && (
            <button type="button" onClick={onClear} className="min-h-[40px] px-2 text-xs font-semibold text-ink-soft underline underline-offset-2">
              Limpar filtros
            </button>
          )}
        </div>
      )}

      <Sheet
        open={sheetOpen}
        onClose={() => onSheetOpenChange(false)}
        title="Recorte do relatório"
        footer={
          <div className="flex gap-2">
            <Button variant="ghost" className="flex-1" onClick={onClear}>Limpar</Button>
            <Button className="flex-[2]" onClick={() => onSheetOpenChange(false)}>Ver {resultLabel}</Button>
          </div>
        }
      >
        <p className="text-xs text-ink-soft mb-4">Os números ao lado de cada opção mostram o que existe nela. Todo o relatório segue este recorte.</p>
        <FilterFields facets={facets} filters={filters} range={range} onChange={onChange} />
      </Sheet>
    </>
  );
}
