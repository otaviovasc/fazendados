import type { ReactNode } from "react";
import { ArrowRight, MessageSquareText } from "lucide-react";
import { formatDay } from "../../../lib/dates";
import { formatLiters } from "../../../lib/format";
import { SHIFT_NAME, SHIFT_ORDER, type GroupRow, type Report } from "./report";
import { Formula, Metric, ShiftDot, pct, signedLiters, signedPct } from "./parts";

export type SectionId = "resumo" | "evolucao" | "lotes" | "animais" | "mudancas" | "lacunas" | "registros";

const r1 = (v: number) => Math.round(v * 10) / 10;
const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

function stepSentence(g: GroupRow, report: Report): ReactNode {
  const s = g.step!;
  const word = s.direction === "estavel" ? "ficou praticamente estável" : s.direction === "subiu" ? "subiu" : "caiu";
  const skipped = s.skippedDates.map((d) => {
    const inc = report.incompleteControls.find((c) => c.date === d && c.groupId === g.groupId);
    if (inc && report.unit === "L/dia") return `${formatDay(d)} ficou de fora porque faltou o Controle da ${inc.missingShifts.map((m) => SHIFT_NAME[m].toLowerCase()).join(" e da ")}`;
    return `${formatDay(d)} ficou de fora por não ter ${report.unit === "L/dia" ? "dia completo" : "Medição neste Turno"}`;
  });
  return (
    <>
      <strong className="font-semibold">{g.name}</strong> ({g.milkingsPerDay === 2 ? "2 ordenhas" : "1 ordenha"}/dia): comparando os mesmos {s.pairs} Animais,
      a média {word} — de <span className="tnum">{formatLiters(s.previousMean)}</span> em {formatDay(s.previousDate)} para{" "}
      <span className="tnum font-semibold">{formatLiters(s.targetMean)}</span> em {formatDay(s.targetDate)}{" "}
      <span className="tnum text-ink-soft">({signedLiters(s.delta)}, {signedPct(s.ratio)})</span>.
      {skipped.length > 0 && <span className="text-ink-soft"> {skipped.join("; ")}.</span>}
    </>
  );
}

export function Resumo({ report, onGo }: { report: Report; onGo: (id: SectionId) => void }) {
  const t = report.totals;
  const unitWord = report.unit === "L/dia" ? "por dia" : "por ordenha";
  const missingTotal = report.sessions.reduce((acc, s) => acc + s.missingAnimalIds.length, 0);
  const sessionsWithMissing = report.sessions.filter((s) => s.missingAnimalIds.length > 0).length;
  const alwaysBelow = report.groups.reduce((acc, g) => acc + g.alwaysBelow.length, 0);
  const shiftsWithData = SHIFT_ORDER.filter((s) => t.byShift[s].n > 0);

  const sentences: { text: ReactNode; to: SectionId }[] = [];
  for (const g of report.groups) {
    if (g.step) sentences.push({ to: "lotes", text: stepSentence(g, report) });
    else if (g.comparableValues > 0)
      sentences.push({ to: "lotes", text: <><strong className="font-semibold">{g.name}</strong>: só há um Controle com dados comparáveis até aqui — ainda não dá para dizer se mudou.</> });
  }
  for (const g of report.groups) {
    if (!g.distribution) continue;
    const d = g.distribution;
    sentences.push({
      to: "lotes",
      text: (
        <>
          No <strong className="font-semibold">{g.name}</strong>, metade dos Animais fica entre <span className="tnum">{formatLiters(d.p25)}</span> e{" "}
          <span className="tnum">{formatLiters(d.p75)}</span> {unitWord} (mediana <span className="tnum">{formatLiters(d.median)}</span>; de {formatLiters(d.min)} a {formatLiters(d.max)}).
        </>
      ),
    });
  }
  for (const g of report.groups) {
    if (!g.lastControl) continue;
    const lc = g.lastControl;
    if (lc.expected > 0 && lc.measured < lc.expected)
      sentences.push({ to: "lacunas", text: <>No Controle de {formatDay(lc.date)}, {lc.measured} de {lc.expected} Animais da Lotação do {g.name} foram medidos — {plural(lc.expected - lc.measured, "ficou", "ficaram")} sem Medição.</> });
  }
  sentences.push(
    report.signals.length
      ? { to: "mudancas", text: <>{plural(report.signals.length, "Animal se afastou", "Animais se afastaram")} do movimento do próprio Lote no último Controle. Vale olhar de perto — a mudança sozinha não indica causa.</> }
      : { to: "mudancas", text: <>Nenhum Animal se afastou do movimento do próprio Lote no último Controle.</> }
  );
  if (report.incompleteControls.length)
    sentences.push({ to: "lacunas", text: <>{plural(report.incompleteControls.length, "dia teve", "dias tiveram")} Controle incompleto (faltou um Turno); nesses dias o Litros/dia não é calculado.</> });

  const questions: { q: string; a: string; to: SectionId }[] = [
    { q: "O que mudou no último Controle?", a: report.signals.length ? plural(report.signals.length, "Animal se destacou", "Animais se destacaram") : "Nenhum destaque", to: "mudancas" },
    { q: "Quem faltou medir?", a: missingTotal ? `${plural(missingTotal, "ausência", "ausências")} em ${plural(sessionsWithMissing, "Controle", "Controles")}` : "Ninguém da Lotação", to: "lacunas" },
    { q: "Quem fica sempre abaixo do Lote?", a: alwaysBelow ? plural(alwaysBelow, "Animal", "Animais") : "Ninguém com dados suficientes", to: "lotes" },
    { q: "Há leituras para conferir?", a: report.outliers.length ? plural(report.outliers.length, "leitura", "leituras") : "Nenhuma", to: "mudancas" },
  ];

  return (
    <div className="space-y-4">
      <div className="rounded-2xl border border-ink/5 bg-paper-card overflow-hidden">
        <div className="p-4 md:p-5 border-b border-ink/5 flex items-start gap-3">
          <MessageSquareText size={18} className="text-pasture-600 shrink-0 mt-0.5" />
          <div>
            <h3 className="font-semibold">O que os registros mostram</h3>
            <p className="text-xs text-ink-soft mt-0.5">Frases geradas a partir das Medições do recorte. Toque para ver os detalhes e o cálculo.</p>
          </div>
        </div>
        <ul className="divide-y divide-ink/5">
          {sentences.map((s, i) => (
            <li key={i}>
              <button type="button" onClick={() => onGo(s.to)} className="w-full flex items-start gap-3 px-4 md:px-5 py-3 min-h-[44px] text-left text-sm leading-relaxed hover:bg-ink/[0.03]">
                <span className="flex-1">{s.text}</span>
                <ArrowRight size={15} className="shrink-0 mt-1 text-ink-faint" />
              </button>
            </li>
          ))}
        </ul>
        <p className="px-4 md:px-5 py-3 border-t border-ink/5 text-xs text-ink-faint">
          São observações dos registros, não diagnósticos. A Produção diária e a Coleta da Fazenda são fatos separados e não entram aqui.
        </p>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        {questions.map((q) => (
          <button key={q.q} type="button" onClick={() => onGo(q.to)} className="text-left rounded-2xl border border-ink/5 bg-paper-card p-3.5 min-h-[88px] flex flex-col hover:border-pasture-200 transition">
            <span className="text-xs text-ink-soft leading-snug">{q.q}</span>
            <span className="mt-auto pt-2 text-sm font-semibold flex items-center justify-between gap-2">
              {q.a}
              <ArrowRight size={14} className="text-ink-faint shrink-0" />
            </span>
          </button>
        ))}
      </div>

      <div>
        <p className="text-xs font-semibold uppercase tracking-wide text-ink-faint mb-2">Números do recorte</p>
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          <Metric
            label="Medições individuais"
            nature="medido"
            value={t.measurements}
            detail={`${plural(t.animals, "Animal", "Animais")} · ${plural(t.sessions, "sessão", "sessões")} em ${plural(report.controlDays.length, "data", "datas")}`}
            formula={<p>Contagem de Medições registradas nos Controles do recorte.</p>}
          />
          <Metric
            label="Média por ordenha"
            nature="calculado"
            value={t.meanPerMilking === null ? "—" : formatLiters(r1(t.meanPerMilking))}
            detail={
              <span className="flex flex-col gap-0.5">
                {shiftsWithData.map((s) => (
                  <span key={s} className="inline-flex items-center gap-1.5">
                    <ShiftDot shift={s} />
                    {s === "unica" ? "Única" : SHIFT_NAME[s]} <span className="tnum text-ink-soft">{formatLiters(r1(t.byShift[s].mean!))}</span> <span className="tnum">({t.byShift[s].n})</span>
                  </span>
                ))}
              </span>
            }
            formula={<Formula>soma das Medições ÷ nº de Medições; entre parênteses, quantas Medições há em cada Turno</Formula>}
          />
          <Metric
            label={report.unit === "L/dia" ? "Litros/dia por Animal" : "Média do Turno por Animal"}
            nature="calculado"
            value={
              report.groups.filter((g) => g.mean !== null).length === 0 ? (
                "—"
              ) : (
                <span className="flex flex-col gap-1 text-base md:text-lg">
                  {report.groups
                    .filter((g) => g.mean !== null)
                    .map((g) => (
                      <span key={g.groupId}>
                        {formatLiters(r1(g.mean!))} <span className="text-xs font-normal text-ink-faint">{g.name}</span>
                      </span>
                    ))}
                </span>
              )
            }
            detail={report.unit === "L/dia" ? `${t.completeAnimalDays} dias completos · ${t.incompleteAnimalDays} incompletos ficaram de fora` : "valor da ordenha do Turno escolhido"}
            formula={
              <>
                <Formula>média, por Lote, de (soma das ordenhas do Animal no dia), só em dias com todas as ordenhas medidas</Formula>
                <p className="mt-1">Separado por Lote: 2 ordenhas somam manhã + tarde e não se comparam com 1 ordenha.</p>
              </>
            }
          />
          <Metric
            label="Cobertura dos Controles"
            nature="calculado"
            value={pct(t.coverage)}
            detail={t.coverage === null ? "Sem Lotação registrada nas datas" : `${t.expectedMeasured} de ${t.expected} Animais esperados foram medidos`}
            formula={
              <>
                <Formula>Animais da Lotação medidos ÷ Animais com Lotação no Lote na data, somado por Controle concluído</Formula>
                {t.sessionsWithoutList > 0 && <p className="mt-1">{plural(t.sessionsWithoutList, "sessão anterior", "sessões anteriores")} a qualquer Lotação ficaram de fora.</p>}
              </>
            }
          />
        </div>
      </div>
    </div>
  );
}
