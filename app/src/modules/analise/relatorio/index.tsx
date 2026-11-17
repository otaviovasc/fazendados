import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { CalendarClock, ClipboardList, Milk, SlidersHorizontal } from "lucide-react";
import { useFarm } from "../../../state/store";
import { formatLong, today } from "../../../lib/dates";
import { Button, EmptyState } from "../../../components/ui";
import { DEFAULT_FILTERS, buildFacets, buildReport, type ReportFilters } from "./report";
import { activeFilterCount, filtersFromParams, filtersToParams } from "./filters";
import { Filtros, scopeLabel } from "./Filtros";
import { Resumo, type SectionId } from "./Resumo";
import { Tendencia, type TrendMode } from "./Tendencia";
import { ANIMAL_SORTS, Animais, Lotes, type AnimalSort } from "./Comparacoes";
import { Sinais } from "./Sinais";
import { Lacunas } from "./Lacunas";
import { Registros } from "./Registros";
import { AnimalSheet, SessionSheet } from "./Detalhes";

const SECTIONS: { id: SectionId; label: string }[] = [
  { id: "resumo", label: "Resumo" },
  { id: "mudancas", label: "O que mudou" },
  { id: "lotes", label: "Lotes" },
  { id: "animais", label: "Animais" },
  { id: "evolucao", label: "Evolução" },
  { id: "lacunas", label: "Lacunas" },
  { id: "registros", label: "Registros" },
];

const STALE_AFTER_DAYS = 14;

const daysBetween = (from: string, to: string) =>
  Math.round((Date.parse(`${to}T12:00:00Z`) - Date.parse(`${from}T12:00:00Z`)) / 86_400_000);

export default function RelatorioProducao() {
  const { state } = useFarm();
  const [params, setParams] = useSearchParams();
  const filters = useMemo(() => filtersFromParams(params), [params]);
  const sectionParam = params.get("secao") as SectionId | null;
  const section: SectionId = SECTIONS.some((s) => s.id === sectionParam) ? sectionParam! : "resumo";
  const sortParam = params.get("ordem") as AnimalSort | null;
  const sort: AnimalSort = ANIMAL_SORTS.some((s) => s.value === sortParam) ? sortParam! : "media";
  const desc = params.get("sentido") !== "asc";
  const chartMode: TrendMode = params.get("grafico") === "dia" ? "dia" : "ordenha";
  const [animalId, setAnimalId] = useState<string | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [sheetOpen, setSheetOpen] = useState(false);
  const navRef = useRef<HTMLDivElement>(null);
  const todayIso = today();

  const report = useMemo(() => buildReport(state, filters, todayIso), [state, filters, todayIso]);
  const facets = useMemo(() => buildFacets(state, filters, todayIso), [state, filters, todayIso]);

  // Mantém a seção ativa visível na barra rolável (celular).
  useEffect(() => {
    navRef.current?.querySelector<HTMLElement>('[aria-current="page"]')?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [section]);

  const setParam = useCallback(
    (entries: Record<string, string | null>) =>
      setParams(
        (prev) => {
          const p = new URLSearchParams(prev);
          for (const [k, v] of Object.entries(entries)) {
            if (v === null) p.delete(k);
            else p.set(k, v);
          }
          return p;
        },
        { replace: true }
      ),
    [setParams]
  );

  const update = useCallback(
    (next: Partial<ReportFilters>) =>
      setParams(
        (prev) => {
          const merged = { ...filtersFromParams(prev), ...next };
          // Filtro inteligente: um Lote sem o Turno escolhido volta para o dia inteiro.
          if (next.groupId !== undefined && merged.groupId && merged.shift !== "todos") {
            const has = state.sessions.some((s) => s.groupId === merged.groupId && s.shift === merged.shift);
            if (!has) merged.shift = "todos";
          }
          return filtersToParams(merged, prev);
        },
        { replace: true }
      ),
    [setParams, state.sessions]
  );
  const clear = useCallback(() => setParams((prev) => filtersToParams(DEFAULT_FILTERS, prev), { replace: true }), [setParams]);
  const go = (id: SectionId) => {
    setParam({ secao: id === "resumo" ? null : id });
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const openAnimal = report.animals.find((a) => a.animalId === animalId) ?? null;
  const openSession = report.sessions.find((s) => s.session.id === sessionId) ?? null;

  if (state.sessions.length === 0) {
    return (
      <EmptyState
        icon={<Milk size={32} />}
        title="Ainda não há Controle leiteiro registrado"
        hint="Este relatório lê as Medições individuais dos Controles. Registre um Controle no módulo Leite ou pelo Assistente para começar."
      />
    );
  }

  const t = report.totals;
  const lastAny = state.sessions.map((s) => s.date).sort().at(-1)!;
  const sinceLast = daysBetween(lastAny, todayIso);
  const resultLabel = `${t.measurements} Medições · ${t.animals} Animais`;
  const count = activeFilterCount(filters);
  const scope = scopeLabel(facets, filters, report.range);

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-lg font-semibold tracking-tight">Produção individual — {state.farm.name}</h2>
        <p className="text-sm text-ink-soft mt-0.5">O que as Medições dos Controles leiteiros mostram, Lote a Lote e Animal a Animal.</p>
      </div>

      {sinceLast > STALE_AFTER_DAYS && (
        <div className="rounded-2xl border border-ink/10 bg-paper-card px-4 py-3 flex gap-3 items-start">
          <CalendarClock size={18} className="text-ink-soft shrink-0 mt-0.5" />
          <p className="text-sm">
            <span className="font-semibold">O último Controle registrado é de {formatLong(lastAny)}, há {sinceLast} dias.</span>{" "}
            <span className="text-ink-soft">Tudo abaixo descreve aquele período, não a situação de hoje.</span>
          </p>
        </div>
      )}

      <Filtros
        facets={facets}
        filters={filters}
        range={report.range}
        resultLabel={resultLabel}
        onChange={update}
        onClear={clear}
        sheetOpen={sheetOpen}
        onSheetOpenChange={setSheetOpen}
      />

      <nav aria-label="Seções do relatório" className="sticky top-0 z-10 -mx-4 px-4 md:mx-0 md:px-0 pt-2 pb-2 bg-paper/95 backdrop-blur space-y-2">
        <button
          type="button"
          onClick={() => setSheetOpen(true)}
          className="w-full flex items-center gap-2 rounded-xl border border-ink/10 bg-paper-card px-3.5 min-h-[44px] text-left md:hidden"
          aria-label={`Recorte atual: ${scope}. Alterar`}
        >
          <SlidersHorizontal size={16} className="text-pasture-600 shrink-0" />
          <span className="flex-1 min-w-0 text-sm truncate">{scope}</span>
          <span className="text-xs font-semibold text-pasture-700 shrink-0">Alterar{count > 0 && ` (${count})`}</span>
        </button>
        <div ref={navRef} className="flex gap-1.5 overflow-x-auto">
          {SECTIONS.map((s) => (
            <button
              key={s.id}
              type="button"
              aria-current={section === s.id ? "page" : undefined}
              onClick={() => go(s.id)}
              className={`shrink-0 rounded-xl px-3.5 min-h-[44px] text-sm font-medium transition ${section === s.id ? "bg-ink text-paper" : "text-ink-soft hover:bg-ink/5"}`}
            >
              {s.label}
            </button>
          ))}
        </div>
      </nav>

      {report.selectedAnimalWithoutData && (
        <div className="rounded-2xl border border-ink/10 bg-paper-card p-4 text-sm flex flex-wrap items-center gap-3">
          <span className="flex-1 min-w-[12rem]">
            <span className="font-semibold">{report.selectedAnimalWithoutData.name}</span> não tem Medição neste recorte.
          </span>
          {(filters.groupId || filters.shift !== "todos") && (
            <Button variant="secondary" onClick={() => update({ groupId: null, shift: "todos" })}>Ver em todos os Lotes e Turnos</Button>
          )}
        </div>
      )}

      {t.sessions === 0 ? (
        <EmptyState icon={<ClipboardList size={28} />} title="Nenhum Controle leiteiro neste recorte" hint="Amplie o período, troque o Turno ou limpe os filtros." action={<Button variant="secondary" onClick={clear}>Limpar filtros</Button>} />
      ) : (
        <>
          {section === "resumo" && <Resumo report={report} onGo={go} />}
          {section === "mudancas" && <Sinais report={report} onOpenAnimal={(a) => setAnimalId(a.animalId)} />}
          {section === "lotes" && <Lotes report={report} onSelectGroup={(groupId) => update({ groupId })} onOpenAnimal={(a) => setAnimalId(a.animalId)} />}
          {section === "animais" && (
            <Animais
              report={report}
              sort={sort}
              desc={desc}
              onSort={(s, d) => setParam({ ordem: s === "media" ? null : s, sentido: d ? null : "asc" })}
              onOpenAnimal={(a) => setAnimalId(a.animalId)}
            />
          )}
          {section === "evolucao" && (
            <Tendencia
              report={report}
              shiftFiltered={filters.shift !== "todos"}
              mode={chartMode}
              onModeChange={(m) => setParam({ grafico: m === "dia" ? "dia" : null })}
              onOpenSession={(s) => setSessionId(s.session.id)}
            />
          )}
          {section === "lacunas" && <Lacunas report={report} onOpenAnimal={(a) => setAnimalId(a.animalId)} onOpenSession={(s) => setSessionId(s.session.id)} />}
          {section === "registros" && <Registros report={report} state={state} />}
        </>
      )}

      <AnimalSheet
        animal={openAnimal}
        unit={report.unit}
        filteredToAnimal={filters.animalId !== null}
        onClose={() => setAnimalId(null)}
        onFilter={(id) => {
          setAnimalId(null);
          update({ animalId: id });
        }}
      />
      <SessionSheet summary={openSession} state={state} onClose={() => setSessionId(null)} />
    </div>
  );
}
