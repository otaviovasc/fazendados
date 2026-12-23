import { animalLabel } from "../../../domain/animalIdentity";
import { Link } from "react-router-dom";
import type { FarmState } from "../../../domain/types";
import { Button, CoverageBadge, Sheet } from "../../../components/ui";
import { formatDay, formatLong, formatWeekday } from "../../../lib/dates";
import { formatLiters } from "../../../lib/format";
import { SHIFT_NAME, SHIFT_ORDER, type AnimalRow, type SessionSummary } from "./report";
import { Liters, NatureTag, ShiftDot, signedLiters, signedPct } from "./parts";

function Stat({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="rounded-xl bg-paper-sunken px-3 py-2">
      <p className="text-[11px] text-ink-faint">{label}</p>
      <div className="font-semibold tnum">{children}</div>
    </div>
  );
}

export function AnimalSheet({
  animal,
  unit,
  filteredToAnimal,
  onClose,
  onFilter,
}: {
  animal: AnimalRow | null;
  unit: "L/dia" | "L/ordenha";
  filteredToAnimal: boolean;
  onClose: () => void;
  onFilter: (id: string) => void;
}) {
  if (!animal) return null;
  const shiftFiltered = unit === "L/ordenha";
  const shiftsShown = SHIFT_ORDER.filter((s) => animal.days.some((d) => d.values[s] !== undefined));
  return (
    <Sheet
      open
      onClose={onClose}
      title={animalLabel(animal)}
      footer={
        <div className="flex gap-2">
          <Link to={`/rebanho/${animal.animalId}`} className="flex-1 inline-flex items-center justify-center rounded-xl px-4 min-h-[44px] text-sm font-semibold text-ink-soft hover:bg-ink/5">
            Ficha do Animal
          </Link>
          {!filteredToAnimal && (
            <Button className="flex-1" onClick={() => onFilter(animal.animalId)}>Filtrar relatório</Button>
          )}
        </div>
      }
    >
      <p className="text-xs text-ink-soft mb-3">
        {animal.groupNames.join(", ")} nos Controles do período
        {animal.currentGroupName && ` · Lotação atual: ${animal.currentGroupName}`}
        {animal.status === "arquivado" && " · arquivado"}
      </p>
      <div className="grid grid-cols-2 gap-2 mb-4">
        <Stat label={shiftFiltered ? "Média por ordenha" : "Litros/dia médio"}>
          <Liters value={animal.mean === null ? null : Math.round(animal.mean * 10) / 10} />
          <span className="block text-[11px] text-ink-faint font-normal">{animal.comparableValues} {animal.comparableValues === 1 ? "valor" : "valores"} comparáveis</span>
        </Stat>
        <Stat label="Datas medidas">{animal.measuredDays} de {animal.relevantDays}<span className="block text-[11px] text-ink-faint font-normal">em que era esperado ou foi medido</span></Stat>
        <Stat label="Cobertura"><CoverageBadge ratio={animal.coverage} /></Stat>
        <Stat label="Posição no Lote">
          <span className="text-sm">
            {animal.consistency.compared === 0
              ? "—"
              : `abaixo da mediana em ${animal.consistency.below} de ${animal.consistency.compared}`}
          </span>
        </Stat>
      </div>

      {animal.signal && (
        <div className="rounded-xl border border-ink/10 p-3 mb-4 text-sm">
          <p className="font-medium mb-1">Último Controle × histórico <NatureTag kind="calculado" /></p>
          <p className="text-ink-soft text-xs leading-relaxed">
            Em {formatDay(animal.signal.targetDate)}: <span className="tnum text-ink font-medium">{formatLiters(animal.signal.value)}</span>
            <br />Referência (mediana de {animal.signal.referenceDates.map(formatDay).join(", ")}): <span className="tnum text-ink font-medium">{formatLiters(animal.signal.reference)}</span>
            <br />Variação do Animal: <span className="tnum text-ink font-medium">{signedLiters(animal.signal.delta)}</span> · do Lote: <span className="tnum">{signedLiters(animal.signal.groupTypical)}</span>
            <br />Afastamento do Lote: <span className="tnum text-ink font-medium">{signedLiters(animal.signal.relative)} ({signedPct(animal.signal.ratio)})</span>
            {animal.signal.notable ? " — acima do limite de destaque" : " — dentro do esperado"}
          </p>
          <p className="text-xs text-ink-faint mt-1">Observação para conferir; a variação sozinha não indica causa.</p>
        </div>
      )}
      {animal.sparse && (
        <p className="rounded-xl bg-ink/5 px-3 py-2 text-xs text-ink-soft mb-4">Poucos dias medidos: use estes números como registro, não como comparação.</p>
      )}

      <p className="text-xs font-semibold uppercase tracking-wide text-ink-faint mb-2">Medições por dia <NatureTag kind="medido" /></p>
      <ul className="divide-y divide-ink/5 rounded-xl border border-ink/5">
        {[...animal.days].reverse().map((d) => (
          <li key={`${d.date}-${d.groupId}`} className="px-3 py-2.5 text-sm">
            <div className="flex items-center justify-between gap-2">
              <span className="font-medium tnum">{formatWeekday(d.date)} {formatDay(d.date)}</span>
              {!shiftFiltered && (d.value !== null ? <span className="tnum font-semibold">{formatLiters(d.value)} <span className="text-xs text-ink-faint font-normal">/dia</span></span> : <span className="text-xs text-ink-faint italic">dia incompleto</span>)}
            </div>
            <div className="flex flex-wrap gap-x-4 gap-y-0.5 mt-1 text-xs text-ink-soft">
              {shiftsShown.filter((s) => d.expectedShifts.includes(s) || d.values[s] !== undefined).map((s) => (
                <span key={s} className="inline-flex items-center gap-1.5">
                  <ShiftDot shift={s} />{SHIFT_NAME[s]}: {d.values[s] !== undefined ? <span className="tnum text-ink">{formatLiters(d.values[s]!)}</span> : <span className="italic text-ink-faint">sem medição</span>}
                </span>
              ))}
            </div>
            {d.gap && <p className="text-[11px] text-ink-faint mt-0.5">{d.gap}</p>}
          </li>
        ))}
      </ul>
    </Sheet>
  );
}

export function SessionSheet({ summary, state, onClose }: { summary: SessionSummary | null; state: FarmState; onClose: () => void }) {
  if (!summary) return null;
  const s = summary.session;
  const names = new Map(state.animals.map((a) => [a.id, animalLabel(a)]));
  const noAsg = new Set(summary.noAssignment.map((r) => r.id));
  const other = new Set(summary.otherGroup.map((r) => r.id));
  const rows = [...summary.records].sort((a, b) => b.liters - a.liters);
  return (
    <Sheet open onClose={onClose} title={`${summary.groupName} · ${SHIFT_NAME[s.shift]}`}>
      <p className="text-sm text-ink-soft mb-3">
        {formatLong(s.date)} · Controle {s.status === "concluido" ? "concluído" : "em andamento"} · registrado {s.origin === "assistente" ? "pelo Assistente (confirmado)" : "manualmente"}
      </p>
      <div className="grid grid-cols-2 gap-2 mb-2">
        <Stat label="Medições">{summary.records.length}{summary.expectedAnimalIds.length > 0 && <span className="text-xs text-ink-faint font-normal"> de {summary.expectedAnimalIds.length} esperadas</span>}</Stat>
        <Stat label="Média por Medição"><Liters value={summary.mean === null ? null : Math.round(summary.mean * 10) / 10} /></Stat>
        <Stat label="Menor · maior">{summary.min !== null ? `${formatLiters(summary.min)} · ${formatLiters(summary.max!)}` : "—"}</Stat>
        <Stat label="Soma das Medições"><Liters value={summary.sum} /></Stat>
      </div>
      <p className="text-xs text-ink-faint mb-4">A soma das Medições deste Controle descreve só os Animais medidos neste Turno. Não é a Produção diária da Fazenda.</p>

      {summary.missingAnimalIds.length > 0 && (
        <div className="mb-4">
          <p className="text-xs font-semibold uppercase tracking-wide text-ink-faint mb-2">Na Lotação, sem Medição ({summary.missingAnimalIds.length})</p>
          <div className="flex flex-wrap gap-1.5">
            {summary.missingAnimalIds.map((id) => (
              <span key={id} className="rounded-full bg-ink/5 px-2.5 py-1 text-xs text-ink-soft">{names.get(id) ?? "Animal"}</span>
            ))}
          </div>
        </div>
      )}
      {summary.expectedAnimalIds.length === 0 && (
        <p className="rounded-xl bg-ink/5 px-3 py-2 text-xs text-ink-soft mb-4">Nenhum Animal tinha Lotação neste Lote na data, então não há lista esperada para comparar.</p>
      )}

      <p className="text-xs font-semibold uppercase tracking-wide text-ink-faint mb-2">Medições, da maior para a menor</p>
      <ul className="divide-y divide-ink/5 rounded-xl border border-ink/5">
        {rows.map((r) => (
          <li key={r.id} className="px-3 py-2 flex items-center justify-between gap-2 text-sm">
            <span className="min-w-0 truncate">
              {animalLabel({ name: r.animalName, tag: r.animalTag })}
              {other.has(r.id) && <span className="text-[11px] text-ink-faint"> · Lotação em outro Lote</span>}
              {noAsg.has(r.id) && <span className="text-[11px] text-ink-faint"> · antes da Lotação</span>}
            </span>
            <span className="tnum font-medium">{formatLiters(r.liters)}</span>
          </li>
        ))}
      </ul>
    </Sheet>
  );
}
