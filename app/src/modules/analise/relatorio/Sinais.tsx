import { animalLabel } from "../../../domain/animalIdentity";
import { Activity, ChevronDown, ScanSearch, TrendingDown, TrendingUp } from "lucide-react";
import { EmptyState } from "../../../components/ui";
import { formatDay, formatLong } from "../../../lib/dates";
import { formatLiters } from "../../../lib/format";
import {
  OUTLIER_MIN_LITERS,
  OUTLIER_MIN_RATIO,
  OUTLIER_MIN_REFERENCE,
  SHIFT_NAME,
  SHIFT_RATIO_MIN_LITERS,
  SIGNAL_MIN_RATIO,
  SIGNAL_REFERENCE_DATES,
  type AnimalRow,
  type GroupRow,
  type Report,
} from "./report";
import { Formula, RowButton, SectionCard, ShowMore, signedLiters, signedPct, useShowMore } from "./parts";

const dates = (list: string[]) => list.map(formatDay).join(", ");

function SignalRow({ a, unit, onOpen }: { a: AnimalRow; unit: string; onOpen: () => void }) {
  const s = a.signal!;
  const down = s.relative < 0;
  return (
    <RowButton onClick={onOpen} label={`Abrir registros de ${animalLabel(a)}`}>
      <div className="flex items-start gap-3">
        <div className="min-w-0 flex-1">
          <p className="font-medium">{animalLabel(a)}</p>
          <p className="text-xs text-ink-soft mt-0.5 leading-relaxed">
            {formatDay(s.targetDate)}: <span className="tnum font-medium text-ink">{formatLiters(s.value)}</span> · antes, mediana <span className="tnum font-medium text-ink">{formatLiters(s.reference)}</span> ({dates(s.referenceDates)})
            <br />
            Variou <span className="tnum">{signedLiters(s.delta)}</span>; o Lote variou <span className="tnum">{signedLiters(s.groupTypical)}</span> no mesmo intervalo.
          </p>
        </div>
        <div className="text-right shrink-0">
          {/* Cor neutra: queda ou alta é observação, não julgamento. */}
          <p className="tnum font-semibold inline-flex items-center gap-1">
            {down ? <TrendingDown size={14} aria-label="abaixo do Lote" /> : <TrendingUp size={14} aria-label="acima do Lote" />}
            {signedLiters(s.relative)}
          </p>
          <p className="text-xs text-ink-faint tnum">{signedPct(s.ratio)} · {unit}</p>
        </div>
      </div>
    </RowButton>
  );
}

function GroupSignals({ g, report, onOpenAnimal }: { g: GroupRow; report: Report; onOpenAnimal: (a: AnimalRow) => void }) {
  const withSignal = report.animals.filter((a) => a.signal && a.signal.groupId === g.groupId);
  const below = withSignal
    .filter((a) => !a.signal!.notable)
    .sort((a, b) => Math.abs(b.signal!.relative) - Math.abs(a.signal!.relative))
    .slice(0, 5);
  const target = withSignal[0]?.signal?.targetDate ?? g.step?.targetDate ?? null;
  return (
    <div className="border-t border-ink/5 first:border-t-0">
      <div className="px-4 md:px-5 pt-4 pb-2">
        <p className="font-semibold text-sm">{g.name} {target && <span className="font-normal text-ink-soft">· Controle de {formatDay(target)}</span>}</p>
        <p className="text-xs text-ink-soft mt-0.5">
          {withSignal.length} Animais com referência suficiente. Limite: afastamento ≥ {formatLiters(g.signalThreshold)} e ≥ {Math.round(SIGNAL_MIN_RATIO * 100)}% da referência do Animal.
        </p>
      </div>
      {withSignal.length === 0 ? (
        <p className="px-4 md:px-5 pb-4 text-sm text-ink-faint">Sem Animais com pelo menos 2 Controles anteriores comparáveis.</p>
      ) : g.signals.length === 0 ? (
        <p className="px-4 md:px-5 pb-3 text-sm">Nenhum Animal se afastou do movimento do Lote além do limite.</p>
      ) : (
        <ul className="divide-y divide-ink/5">
          {g.signals.map((a) => (
            <li key={a.animalId}><SignalRow a={a} unit={report.unit} onOpen={() => onOpenAnimal(a)} /></li>
          ))}
        </ul>
      )}
      {below.length > 0 && (
        <details className="border-t border-ink/5 group">
          <summary className="px-4 md:px-5 min-h-[44px] flex items-center justify-between gap-2 text-xs font-medium text-ink-soft cursor-pointer list-none [&::-webkit-details-marker]:hidden">
            Maiores afastamentos abaixo do limite ({below.length}) — para referência
            <ChevronDown size={15} className="shrink-0 transition-transform group-open:rotate-180" />
          </summary>
          <ul className="divide-y divide-ink/5 opacity-80">
            {below.map((a) => (
              <li key={a.animalId}><SignalRow a={a} unit={report.unit} onOpen={() => onOpenAnimal(a)} /></li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

export function Sinais({ report, onOpenAnimal }: { report: Report; onOpenAnimal: (a: AnimalRow) => void }) {
  const outPage = useShowMore(15);
  const animalById = new Map(report.animals.map((a) => [a.animalId, a]));

  return (
    <div className="space-y-4">
      <SectionCard
        icon={Activity}
        title="O que mudou no último Controle"
        subtitle="Animais que mudaram diferente do resto do Lote. Se o Lote todo sobe ou cai junto, ninguém se destaca por isso. É um ponto para olhar no campo — não indica causa, saúde ou fase da lactação."
        how={
          <>
            <Formula>Referência do Animal = mediana dos seus valores nos até {SIGNAL_REFERENCE_DATES} Controles comparáveis anteriores do Lote (mínimo 2), mesmo fora do período</Formula>
            <Formula>Variação típica do Lote = mediana das variações de todos os Animais com referência</Formula>
            <Formula>Afastamento = (último valor − referência) − variação típica do Lote</Formula>
            <p>Destaque quando o afastamento passa de 2 L/dia (Lote de 2 ordenhas) ou 1,5 L (1 ordenha ou um Turno) e também de {Math.round(SIGNAL_MIN_RATIO * 100)}% da referência. Valores em {report.unit}.</p>
          </>
        }
      >
        {report.groups.length === 0 ? (
          <EmptyState icon={<Activity size={28} />} title="Nenhum Lote no recorte" />
        ) : (
          report.groups.map((g) => <GroupSignals key={g.groupId} g={g} report={report} onOpenAnimal={onOpenAnimal} />)
        )}
      </SectionCard>

      <SectionCard
        icon={ScanSearch}
        title="Leituras para conferir"
        subtitle="Medições que destoam do histórico do próprio Animal. Podem ser reais, erro de digitação ou de caderno — confira a Captura original antes de concluir."
        how={
          <>
            <Formula>Distante do padrão: |Medição − mediana das outras Medições do Animal no mesmo Turno| ≥ {formatLiters(OUTLIER_MIN_LITERS)} e ≥ {Math.round(OUTLIER_MIN_RATIO * 100)}% (mínimo {OUTLIER_MIN_REFERENCE} outras)</Formula>
            <Formula>Manhã × tarde desproporcionais: razão tarde/manhã fora da faixa usual do Lote (quartis ± 1,5 × intervalo) e diferença ≥ {formatLiters(SHIFT_RATIO_MIN_LITERS)}</Formula>
            <p>Medição registrada como 0,0 L sempre aparece: é um registro, diferente de “sem medição”.</p>
          </>
        }
      >
        {report.outliers.length === 0 ? (
          <EmptyState icon={<ScanSearch size={28} />} title="Nenhuma leitura para conferir" hint="Todas as Medições com histórico suficiente ficaram dentro do padrão do próprio Animal." />
        ) : (
          <>
            <ul className="divide-y divide-ink/5">
              {report.outliers.slice(0, outPage.limit).map((o) => {
                const animal = animalById.get(o.record.animalId);
                return (
                  <li key={o.id}>
                    <RowButton onClick={() => animal && onOpenAnimal(animal)} label={`Abrir registros de ${animalLabel({ name: o.record.animalName, tag: o.record.animalTag })}`}>
                      <div className="flex items-start gap-3">
                        <div className="min-w-0 flex-1">
                          <p className="font-medium">{animalLabel({ name: o.record.animalName, tag: o.record.animalTag })}</p>
                          <p className="text-xs text-ink-soft mt-0.5">{formatLong(o.record.date)} · {o.record.groupName} · {o.reason === "turnos_desproporcionais" ? "manhã e tarde" : SHIFT_NAME[o.record.shift]}</p>
                          <p className="text-xs text-ink-faint mt-0.5">
                            {o.reason === "zero_registrado"
                              ? "Registrada como 0,0 L — conferir se era ausência"
                              : o.reason === "turnos_desproporcionais"
                                ? `Manhã ${formatLiters(o.pair!.manha)}, tarde ${formatLiters(o.pair!.tarde)}; no Lote a tarde costuma ser ${Math.round(o.pair!.typicalRatio * 100)}% da manhã`
                                : `Costuma ter ${formatLiters(o.reference!)} neste Turno (mediana de ${o.referenceCount} Medições)`}
                          </p>
                        </div>
                        {o.reason !== "turnos_desproporcionais" && (
                          <div className="text-right shrink-0">
                            <p className="tnum font-semibold">{formatLiters(o.record.liters)}</p>
                            {o.reason === "distante_da_mediana" && <p className="text-xs text-ink-faint tnum">{signedLiters(o.deviation)}</p>}
                          </div>
                        )}
                      </div>
                    </RowButton>
                  </li>
                );
              })}
            </ul>
            <ShowMore shown={Math.min(outPage.limit, report.outliers.length)} total={report.outliers.length} onMore={outPage.more} />
          </>
        )}
      </SectionCard>
    </div>
  );
}
