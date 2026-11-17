import { useMemo } from "react";
import { ArrowDownUp, Beef, Layers } from "lucide-react";
import { CoverageBadge, EmptyState } from "../../../components/ui";
import { formatDay } from "../../../lib/dates";
import { formatLiters } from "../../../lib/format";
import { MIN_VALUES_FOR_COMPARISON, SHIFT_NAME, SHIFT_ORDER, type AnimalRow, type Distribution, type GroupRow, type Report } from "./report";
import { Formula, Liters, RowButton, SectionCard, ShiftDot, ShowMore, pct, signedLiters, signedPct, useShowMore } from "./parts";

const r1 = (v: number) => Math.round(v * 10) / 10;

/** Faixa do Lote: mínimo–máximo (linha), metade central (barra) e mediana (marca). */
function DistributionBar({ d, unit }: { d: Distribution; unit: string }) {
  const span = d.max - d.min || 1;
  const x = (v: number) => `${((v - d.min) / span) * 100}%`;
  return (
    <div>
      <div className="relative h-8" role="img" aria-label={`Metade dos Animais entre ${formatLiters(d.p25)} e ${formatLiters(d.p75)}, mediana ${formatLiters(d.median)}, de ${formatLiters(d.min)} a ${formatLiters(d.max)}`}>
        <div className="absolute top-1/2 inset-x-0 h-0.5 -translate-y-1/2 bg-ink/15 rounded" />
        <div className="absolute top-1.5 bottom-1.5 rounded-md bg-pasture-200" style={{ left: x(d.p25), width: `calc(${x(d.p75)} - ${x(d.p25)})` }} />
        <div className="absolute top-0.5 bottom-0.5 w-0.5 bg-pasture-700 rounded" style={{ left: x(d.median) }} />
      </div>
      <div className="flex justify-between gap-2 text-[11px] text-ink-faint tnum">
        <span>{formatLiters(d.min)}</span>
        <span className="text-ink-soft text-center">metade: {formatLiters(d.p25)} – {formatLiters(d.p75)} · mediana {formatLiters(d.median)}</span>
        <span>{formatLiters(d.max)}</span>
      </div>
      <p className="text-[11px] text-ink-faint mt-0.5">Média de cada Animal no recorte, em {unit}; {d.n} Animais com valor.</p>
    </div>
  );
}

function AnimalChips({ title, hint, animals, onOpen }: { title: string; hint: string; animals: AnimalRow[]; onOpen: (a: AnimalRow) => void }) {
  if (animals.length === 0) return null;
  return (
    <div>
      <p className="text-sm font-medium">{title} <span className="text-ink-faint font-normal tnum">({animals.length})</span></p>
      <p className="text-xs text-ink-soft mb-2">{hint}</p>
      <div className="flex flex-wrap gap-1.5">
        {animals.map((a) => (
          <button key={a.animalId} type="button" onClick={() => onOpen(a)} className="rounded-full bg-ink/5 hover:bg-ink/10 px-3 min-h-[36px] text-xs">
            {a.name} <span className="tnum text-ink-soft">{a.mean !== null && formatLiters(r1(a.mean))}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

function GroupCard({ g, report, onOpenAnimal, onSelectGroup }: { g: GroupRow; report: Report; onOpenAnimal: (a: AnimalRow) => void; onSelectGroup?: () => void }) {
  const s = g.step;
  return (
    <div className="p-4 md:p-5 space-y-4">
      <div className="flex items-start justify-between gap-2">
        <div>
          <p className="font-semibold">{g.name}</p>
          <p className="text-xs text-ink-faint">{g.milkingsPerDay === 2 ? "2 ordenhas por dia" : "1 ordenha por dia"} · {g.controlDays} datas · {g.animals} Animais medidos</p>
        </div>
        {onSelectGroup && (
          <button type="button" onClick={onSelectGroup} className="min-h-[44px] -my-2 px-2 text-xs font-medium text-pasture-700 shrink-0">Ver só este Lote</button>
        )}
      </div>

      <div className="rounded-xl bg-paper-sunken p-3">
        <p className="text-xs font-semibold uppercase tracking-wide text-ink-faint mb-1">Último Controle × anterior</p>
        {s ? (
          <>
            <p className="text-sm">
              <span className="tnum">{formatLiters(s.previousMean)}</span> → <span className="tnum font-semibold">{formatLiters(s.targetMean)}</span>{" "}
              <span className="text-ink-soft tnum">({signedLiters(s.delta)}, {signedPct(s.ratio)})</span>
            </p>
            <p className="text-xs text-ink-soft mt-0.5">
              {formatDay(s.previousDate)} → {formatDay(s.targetDate)} · mesmos {s.pairs} Animais · {s.direction === "estavel" ? "praticamente estável" : s.direction === "subiu" ? "subiu" : "caiu"}
              {s.skippedDates.length > 0 && ` · ${s.skippedDates.map(formatDay).join(", ")} ficou de fora (${g.unit === "L/dia" ? "sem dia completo" : "sem Medição neste Turno"})`}
            </p>
          </>
        ) : (
          <p className="text-sm text-ink-soft">Ainda não há dois Controles com dados comparáveis.</p>
        )}
        {g.lastControl && (
          <p className="text-xs text-ink-soft mt-1">
            Em {formatDay(g.lastControl.date)}: {g.lastControl.measured} medidos
            {g.lastControl.expected > 0 && ` de ${g.lastControl.expected} da Lotação`}
            {report.unit === "L/dia" && g.milkingsPerDay === 2 && ` · ${g.lastControl.complete} com as duas ordenhas`}
          </p>
        )}
      </div>

      {g.distribution && <DistributionBar d={g.distribution} unit={g.unit} />}

      <dl className="grid grid-cols-2 gap-x-4 gap-y-1.5 text-sm">
        {SHIFT_ORDER.filter((sh) => g.byShift[sh]).map((sh) => (
          <div key={sh} className="contents">
            <dt className="flex items-center gap-1.5 text-ink-soft"><ShiftDot shift={sh} />Média {SHIFT_NAME[sh].toLowerCase()}</dt>
            <dd className="text-right"><Liters value={g.byShift[sh]!.mean === null ? null : r1(g.byShift[sh]!.mean!)} className="font-semibold" /> <span className="text-xs text-ink-faint">({g.byShift[sh]!.n})</span></dd>
          </div>
        ))}
        <dt className="text-ink-soft">Cobertura</dt>
        <dd className="text-right">
          {g.coverage === null ? <span className="text-xs text-ink-faint">sem Lotação na data</span> : <CoverageBadge ratio={g.coverage} />}
          {g.coverage !== null && <span className="block text-[11px] text-ink-faint tnum">{g.expectedMeasured} de {g.expected} esperados</span>}
        </dd>
      </dl>

      <AnimalChips
        title="Abaixo da mediana do Lote em todos os Controles"
        hint={`Fato do registro em ${MIN_VALUES_FOR_COMPARISON}+ datas comparadas; não explica o motivo.`}
        animals={g.alwaysBelow}
        onOpen={onOpenAnimal}
      />
      <AnimalChips title="Acima da mediana do Lote em todos os Controles" hint="Mesmo critério, do outro lado da mediana." animals={g.alwaysAbove} onOpen={onOpenAnimal} />
    </div>
  );
}

export function Lotes({ report, onSelectGroup, onOpenAnimal }: { report: Report; onSelectGroup: (id: string) => void; onOpenAnimal: (a: AnimalRow) => void }) {
  return (
    <SectionCard
      icon={Layers}
      title="Como está cada Lote"
      subtitle={`Cada Lote é lido separado: Litros/dia depende de quantas ordenhas o Lote faz. Valores em ${report.unit}.`}
      how={
        <>
          <Formula>Último × anterior = média dos mesmos Animais no último Controle do recorte − média deles no Controle comparável anterior</Formula>
          <p>“Mesmos Animais” evita que a média mude só porque entrou ou saiu alguém. Variação abaixo de 3% é descrita como praticamente estável.</p>
          <Formula>Faixa = mínimo, quartis (25% e 75%) e mediana das médias de cada Animal no recorte</Formula>
          <Formula>Sempre abaixo/acima = valor do Animal abaixo/acima da mediana do Lote em todas as datas comparadas (mínimo {MIN_VALUES_FOR_COMPARISON})</Formula>
          <Formula>Cobertura = Animais da Lotação medidos ÷ Animais com Lotação no Lote na data (Controles concluídos)</Formula>
        </>
      }
    >
      {report.groups.length === 0 ? (
        <EmptyState title="Nenhum Lote com Controle neste recorte" />
      ) : (
        <div className={`grid divide-y md:divide-y-0 md:divide-x divide-ink/5 ${report.groups.length > 1 ? "md:grid-cols-2" : "lg:max-w-3xl"}`}>
          {report.groups.map((g) => (
            <GroupCard key={g.groupId} g={g} report={report} onOpenAnimal={onOpenAnimal} onSelectGroup={report.groups.length > 1 ? () => onSelectGroup(g.groupId) : undefined} />
          ))}
        </div>
      )}
    </SectionCard>
  );
}

export type AnimalSort = "media" | "ultimo" | "variacao" | "cobertura" | "nome";
export const ANIMAL_SORTS: { value: AnimalSort; label: string }[] = [
  { value: "media", label: "Média" },
  { value: "ultimo", label: "Último valor" },
  { value: "variacao", label: "Afastamento" },
  { value: "cobertura", label: "Cobertura" },
  { value: "nome", label: "Nome" },
];

function Position({ a }: { a: AnimalRow }) {
  const c = a.consistency;
  if (c.compared < MIN_VALUES_FOR_COMPARISON) return null;
  if (c.below === c.compared) return <span className="text-[11px] rounded-full bg-ink/5 px-2 py-0.5">sempre abaixo da mediana</span>;
  if (c.above === c.compared) return <span className="text-[11px] rounded-full bg-ink/5 px-2 py-0.5">sempre acima da mediana</span>;
  return null;
}

function AnimalRows({ rows, unit, onOpenAnimal }: { rows: AnimalRow[]; unit: string; onOpenAnimal: (a: AnimalRow) => void }) {
  const page = useShowMore(20);
  return (
    <>
      <ul className="divide-y divide-ink/5">
        {rows.slice(0, page.limit).map((a) => (
          <li key={a.animalId} className={a.sparse ? "opacity-60" : ""}>
            <RowButton onClick={() => onOpenAnimal(a)} label={`Abrir registros de ${a.name}`}>
              <div className="grid grid-cols-[1fr_auto] md:grid-cols-[1fr_7rem_8rem_7rem_8rem] gap-x-3 gap-y-1 items-center">
                <div className="min-w-0">
                  <p className="font-medium truncate">{a.name}{a.tag && <span className="text-ink-faint font-normal text-xs"> · brinco {a.tag}</span>}</p>
                  <div className="flex flex-wrap items-center gap-1.5 text-xs text-ink-faint mt-0.5">
                    <Position a={a} />
                    {a.sparse && <span>poucos dados</span>}
                    {a.startedInPeriod && <span>medida desde {formatDay(a.firstEverDate!)}</span>}
                    {a.groupNames.length > 1 && <span>medida em {a.groupNames.join(" e ")}</span>}
                  </div>
                </div>
                <div className="text-right">
                  {a.mean === null ? <span className="text-xs text-ink-faint italic">sem valor completo</span> : <span className="tnum font-semibold">{formatLiters(r1(a.mean))}</span>}
                  <p className="md:hidden text-[11px] text-ink-faint tnum">
                    {a.comparableValues} {a.comparableValues === 1 ? "valor" : "valores"} · {pct(a.coverage)}
                    {a.signal?.notable && ` · ${signedLiters(a.signal.relative)}`}
                  </p>
                </div>
                <span className="hidden md:block text-right text-sm tnum">
                  {a.last ? <>{formatLiters(a.last.value)} <span className="block text-[11px] text-ink-faint">{formatDay(a.last.date)}</span></> : <span className="text-xs text-ink-faint">—</span>}
                </span>
                <span className="hidden md:flex flex-col items-end gap-0.5">
                  <CoverageBadge ratio={a.coverage} />
                  <span className="text-[11px] text-ink-faint tnum">{a.measuredDays} de {a.relevantDays} datas</span>
                </span>
                <span className="hidden md:block text-right text-sm tnum">
                  {a.signal ? (
                    <span className={a.signal.notable ? "font-semibold" : "text-ink-soft"}>{signedLiters(a.signal.relative)}<span className="block text-[11px] text-ink-faint font-normal">vs Lote · {unit}</span></span>
                  ) : (
                    <span className="text-xs text-ink-faint">sem referência</span>
                  )}
                </span>
              </div>
            </RowButton>
          </li>
        ))}
      </ul>
      <ShowMore shown={Math.min(page.limit, rows.length)} total={rows.length} onMore={page.more} />
    </>
  );
}

export function Animais({
  report,
  sort,
  desc,
  onSort,
  onOpenAnimal,
}: {
  report: Report;
  sort: AnimalSort;
  desc: boolean;
  onSort: (sort: AnimalSort, desc: boolean) => void;
  onOpenAnimal: (a: AnimalRow) => void;
}) {
  // Agrupado por Lote: Litros/dia de Lote com 2 ordenhas não se compara com Lote de 1 ordenha.
  const sections = useMemo(() => {
    const key = (a: AnimalRow): number | null =>
      sort === "media" ? a.mean : sort === "ultimo" ? a.last?.value ?? null : sort === "cobertura" ? a.coverage : sort === "variacao" ? a.signal?.relative ?? null : null;
    const sorted = [...report.animals].sort((a, b) => {
      if (sort === "nome") return a.name.localeCompare(b.name, "pt-BR", { numeric: true }) * (desc ? -1 : 1);
      if ((sort === "media" || sort === "ultimo") && a.sparse !== b.sparse) return a.sparse ? 1 : -1;
      const ka = key(a);
      const kb = key(b);
      if (ka === null && kb === null) return a.name.localeCompare(b.name, "pt-BR", { numeric: true });
      if (ka === null) return 1;
      if (kb === null) return -1;
      return (desc ? kb - ka : ka - kb) || a.name.localeCompare(b.name, "pt-BR", { numeric: true });
    });
    return report.groups.map((g) => ({ group: g, rows: sorted.filter((a) => a.primaryGroupId === g.groupId) })).filter((s) => s.rows.length > 0);
  }, [report.animals, report.groups, sort, desc]);

  return (
    <SectionCard
      icon={Beef}
      title="Cada Animal"
      subtitle={<>Separado por Lote. A lista ordena, não classifica. Com menos de {MIN_VALUES_FOR_COMPARISON} valores comparáveis a linha fica atenuada e vai para o fim.</>}
      how={
        <>
          <Formula>Média = média dos valores comparáveis do Animal no recorte ({report.unit}; dias incompletos não entram)</Formula>
          <Formula>Cobertura = datas com Medição ÷ datas em que o Animal era esperado pela Lotação ou foi medido</Formula>
          <Formula>Afastamento = (último valor − mediana dos seus valores nos até 3 Controles anteriores) − variação típica do Lote</Formula>
          <p>O Animal aparece no Lote do seu Controle mais recente. Nenhum valor ausente é tratado como zero.</p>
        </>
      }
    >
      {report.animals.length === 0 ? (
        <EmptyState icon={<Beef size={28} />} title="Nenhum Animal medido neste recorte" hint="Remova o filtro de dados para comparar ou amplie o período." />
      ) : (
        <>
          <div className="px-4 md:px-5 py-2.5 border-b border-ink/5 flex items-center gap-2 overflow-x-auto">
            <span className="text-xs text-ink-faint shrink-0">Ordenar:</span>
            {ANIMAL_SORTS.map((s) => (
              <button
                key={s.value}
                type="button"
                aria-pressed={sort === s.value}
                onClick={() => (sort === s.value ? onSort(s.value, !desc) : onSort(s.value, s.value !== "nome"))}
                className={`shrink-0 rounded-full px-3 min-h-[40px] text-xs font-medium transition ${sort === s.value ? "bg-ink text-paper" : "bg-ink/5 text-ink-soft"}`}
              >
                {s.label}
              </button>
            ))}
            <button type="button" onClick={() => onSort(sort, !desc)} aria-label={desc ? "Ordem decrescente; inverter" : "Ordem crescente; inverter"} className="shrink-0 size-10 inline-flex items-center justify-center text-ink-soft">
              <ArrowDownUp size={15} />
            </button>
          </div>
          {sections.map(({ group, rows }) => (
            <div key={group.groupId} className="border-b border-ink/5 last:border-b-0">
              <div className="px-4 md:px-5 pt-4 pb-2 flex items-baseline justify-between gap-2">
                <p className="font-semibold text-sm">{group.name}</p>
                <p className="text-xs text-ink-faint">{group.milkingsPerDay === 2 ? "2 ordenhas/dia" : "1 ordenha/dia"} · {rows.length} Animais</p>
              </div>
              <div className="hidden md:grid grid-cols-[1fr_7rem_8rem_7rem_8rem] gap-3 px-5 py-2 text-xs text-ink-faint border-y border-ink/5">
                <span>Animal</span><span className="text-right">Média ({report.unit})</span><span className="text-right">Último valor</span><span className="text-right">Cobertura</span><span className="text-right">Afastamento</span>
              </div>
              <AnimalRows rows={rows} unit={report.unit} onOpenAnimal={onOpenAnimal} />
            </div>
          ))}
        </>
      )}
    </SectionCard>
  );
}
