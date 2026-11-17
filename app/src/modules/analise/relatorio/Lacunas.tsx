import type { ReactNode } from "react";
import { CircleDashed, Info } from "lucide-react";
import { Link } from "react-router-dom";
import { formatDay, formatLong } from "../../../lib/dates";
import { MIN_VALUES_FOR_COMPARISON, SHIFT_NAME, type AnimalRow, type Report, type SessionSummary } from "./report";
import { RowButton, SectionCard } from "./parts";

function Block({ title, count, hint, children }: { title: string; count: number; hint: ReactNode; children: ReactNode }) {
  return (
    <div className="border-t border-ink/5 first:border-t-0">
      <div className="px-4 md:px-5 pt-4 pb-2">
        <p className="font-medium text-sm">
          {title} <span className="tnum text-ink-faint font-normal">({count})</span>
        </p>
        <p className="text-xs text-ink-soft mt-0.5 leading-relaxed">{hint}</p>
      </div>
      {count === 0 ? <p className="px-4 md:px-5 pb-4 text-sm text-ink-faint">Nada a apontar neste filtro.</p> : children}
    </div>
  );
}

export function Lacunas({
  report,
  onOpenAnimal,
  onOpenSession,
}: {
  report: Report;
  onOpenAnimal: (a: AnimalRow) => void;
  onOpenSession: (s: SessionSummary) => void;
}) {
  const sessionsWithMissing = report.sessions.filter((s) => s.missingAnimalIds.length > 0);
  const sessionsWithOther = report.sessions.filter((s) => s.otherGroup.length > 0);
  const sessionsWithoutLotacao = report.sessions.filter((s) => s.noAssignment.length > 0);
  const inProgress = report.sessions.filter((s) => s.session.status === "em_andamento");
  const sparse = report.sparseAnimals.filter((a) => !a.startedInPeriod);
  const periodTooShort = report.controlDays.length < MIN_VALUES_FOR_COMPARISON;

  return (
    <SectionCard
      icon={CircleDashed}
      title="Lacunas e poucos dados"
      subtitle="Tudo aqui é falta de registro ou amostra pequena — não é produção baixa. Ausência nunca entra como zero nas médias."
    >
      <Block
        title="Controles incompletos"
        count={report.incompleteControls.length}
        hint="Dias em que o Lote teve Controle, mas faltou um dos Turnos esperados pelas ordenhas por dia do Lote. Nesses dias o Litros/dia do Lote fica incompleto."
      >
        <ul className="px-4 md:px-5 pb-4 space-y-1.5">
          {report.incompleteControls.map((c) => (
            <li key={`${c.date}-${c.groupId}`} className="text-sm flex items-center gap-2">
              <span className="size-1.5 rounded-full bg-ink-faint shrink-0" />
              <span>
                <span className="font-medium">{c.groupName}</span> — {formatLong(c.date)}: sem Controle {c.missingShifts.map((s) => (s === "unica" ? "da ordenha única" : `da ${SHIFT_NAME[s].toLowerCase()}`)).join(" e ")}
              </span>
            </li>
          ))}
        </ul>
      </Block>

      <Block
        title="Animais da Lotação sem Medição no Controle"
        count={sessionsWithMissing.reduce((acc, s) => acc + s.missingAnimalIds.length, 0)}
        hint="Animais com Lotação no Lote na data do Controle, mas sem Medição registrada. Pode ser Animal seco, fora da ordenha ou esquecido — o registro não diz qual."
      >
        <ul className="divide-y divide-ink/5">
          {sessionsWithMissing.map((s) => (
            <li key={s.session.id}>
              <RowButton onClick={() => onOpenSession(s)} label={`Ver Controle de ${formatLong(s.session.date)}, ${s.groupName}`}>
                <div className="flex items-center justify-between gap-3 text-sm">
                  <span>{formatDay(s.session.date)} · {s.groupName} · {SHIFT_NAME[s.session.shift]}</span>
                  <span className="tnum text-ink-soft shrink-0">{s.missingAnimalIds.length} de {s.expectedAnimalIds.length}</span>
                </div>
              </RowButton>
            </li>
          ))}
        </ul>
      </Block>

      <Block
        title="Medidos no Lote errado pela Lotação"
        count={report.totals.otherGroup}
        hint="O Animal foi medido no Controle de um Lote, mas na data a Lotação dele era outro Lote. Vale conferir se a Lotação precisa ser movida — a Medição continua valendo."
      >
        <ul className="divide-y divide-ink/5">
          {sessionsWithOther.map((s) => (
            <li key={s.session.id}>
              <RowButton onClick={() => onOpenSession(s)} label={`Ver Controle de ${formatLong(s.session.date)}, ${s.groupName}`}>
                <div className="flex items-center justify-between gap-3 text-sm">
                  <span>{formatDay(s.session.date)} · {s.groupName} · {SHIFT_NAME[s.session.shift]}</span>
                  <span className="tnum text-ink-soft shrink-0">{s.otherGroup.length}</span>
                </div>
              </RowButton>
            </li>
          ))}
        </ul>
      </Block>

      <Block
        title="Começaram a ser medidos neste período"
        count={report.startedAnimals.length}
        hint="A primeira Medição do Animal é deste período, depois do primeiro Controle. Pode ser Animal novo no Lote ou que não era medido antes — o registro não diz qual. Há pouco histórico para comparar."
      >
        <AnimalList animals={report.startedAnimals} onOpen={onOpenAnimal} detail={(a) => `primeira Medição em ${formatDay(a.firstEverDate!)} · ${a.measuredDays} ${a.measuredDays === 1 ? "dia medido" : "dias medidos"}`} />
      </Block>

      {periodTooShort ? (
        <p className="px-4 md:px-5 py-3 border-t border-ink/5 text-xs text-ink-soft">
          O período tem {report.controlDays.length} {report.controlDays.length === 1 ? "data" : "datas"} de Controle: “poucos dados” só faz sentido com {MIN_VALUES_FOR_COMPARISON} ou mais. Amplie o período para ver quem tem pouca amostra.
        </p>
      ) : (
        <Block
          title="Poucos dados para comparar"
          count={sparse.length}
          hint={`Menos de ${MIN_VALUES_FOR_COMPARISON} valores comparáveis no período (dias com todas as ordenhas medidas). Médias destes Animais não sustentam comparação.`}
        >
          <AnimalList animals={sparse} onOpen={onOpenAnimal} detail={(a) => `${a.comparableValues} ${a.comparableValues === 1 ? "valor" : "valores"} · medido em ${a.measuredDays} de ${a.relevantDays} datas`} />
        </Block>
      )}

      <Block
        title="Sem nenhuma Medição no período"
        count={report.unmeasuredAnimals.length}
        hint="Animais ativos que tinham Lotação no Lote de algum Controle do período e não foram medidos nenhuma vez."
      >
        <ul className="px-4 md:px-5 pb-4 flex flex-wrap gap-2">
          {report.unmeasuredAnimals.map((a) => (
            <li key={a.animalId}>
              <Link to={`/rebanho/${a.animalId}`} className="inline-flex items-center min-h-[36px] rounded-full bg-ink/5 px-3 text-xs text-ink-soft hover:bg-ink/10">
                {a.name}<span className="text-ink-faint"> · {a.groupName}</span>
              </Link>
            </li>
          ))}
        </ul>
      </Block>

      {(sessionsWithoutLotacao.length > 0 || inProgress.length > 0) && (
        <div className="px-4 md:px-5 py-3 border-t border-ink/5 text-xs text-ink-soft space-y-1.5">
          {sessionsWithoutLotacao.length > 0 && (
            <p className="flex gap-2">
              <Info size={14} className="shrink-0 mt-0.5" />
              <span>
                {report.totals.noAssignment} Medições ({sessionsWithoutLotacao.map((s) => `${formatDay(s.session.date)} ${s.groupName}`).filter((v, i, arr) => arr.indexOf(v) === i).join(", ")}) são de antes de qualquer Lotação registrada. Elas valem e entram nas médias; só não há lista de esperados para medir a Cobertura. Não é um problema a corrigir.
              </span>
            </p>
          )}
          {inProgress.length > 0 && (
            <p className="flex gap-2">
              <Info size={14} className="shrink-0 mt-0.5" />
              <span>{inProgress.length} {inProgress.length === 1 ? "Controle está" : "Controles estão"} em andamento: ausências ainda não contam.</span>
            </p>
          )}
        </div>
      )}
    </SectionCard>
  );
}

function AnimalList({ animals, onOpen, detail }: { animals: AnimalRow[]; onOpen: (a: AnimalRow) => void; detail: (a: AnimalRow) => string }) {
  return (
    <ul className="divide-y divide-ink/5">
      {animals.map((a) => (
        <li key={a.animalId}>
          <RowButton onClick={() => onOpen(a)} label={`Abrir registros de ${a.name}`}>
            <div className="sm:flex items-center justify-between gap-3 text-sm">
              <p className="font-medium">{a.name}</p>
              <p className="text-xs text-ink-soft">{detail(a)}</p>
            </div>
          </RowButton>
        </li>
      ))}
    </ul>
  );
}
