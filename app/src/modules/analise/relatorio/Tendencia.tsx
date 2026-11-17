import { CalendarDays, TrendingUp } from "lucide-react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { MilkingShift } from "../../../domain/types";
import { formatDay, formatLong, formatWeekday } from "../../../lib/dates";
import { formatLiters } from "../../../lib/format";
import { EmptyState } from "../../../components/ui";
import { Segmented } from "../Segmented";
import { SHIFT_NAME, SHIFT_ORDER, type Report, type SessionSummary, type TrendPoint } from "./report";
import { Formula, Liters, RowButton, SHIFT_COLOR, SectionCard, ShiftTag, pct, rangeLabel } from "./parts";

export type TrendMode = "ordenha" | "dia";
type Mode = TrendMode;

interface TooltipProps {
  active?: boolean;
  payload?: { payload: TrendPoint }[];
  mode: Mode;
}

function TrendTooltip({ active, payload, mode, groups }: TooltipProps & { groups: { id: string; name: string; color: string }[] }) {
  if (!active || !payload?.length) return null;
  const p = payload[0].payload;
  return (
    <div className="rounded-xl border border-ink/10 bg-paper-card px-3 py-2 text-xs shadow-md">
      <p className="font-semibold text-ink mb-1">{formatLong(p.date)}</p>
      {mode === "dia" ? (
        groups.map((g) => (
          <p key={g.id} className="flex items-center gap-1.5 text-ink-soft">
            <span className="inline-block size-2 rounded-full" style={{ background: g.color }} />
            {g.name}: <span className="tnum font-semibold text-ink">{p.byGroup[g.id] == null ? "sem dia completo" : formatLiters(p.byGroup[g.id]!)}</span>
            <span className="text-ink-faint">· {p.nByGroup[g.id] ?? 0} Animais</span>
          </p>
        ))
      ) : (
        SHIFT_ORDER.filter((s) => p.n[s]).map((s) => (
          <p key={s} className="flex items-center gap-1.5 text-ink-soft">
            <span className="inline-block size-2 rounded-full" style={{ background: SHIFT_COLOR[s] }} />
            {SHIFT_NAME[s]}: <span className="tnum font-semibold text-ink">{formatLiters(p[s]!)}</span>
            <span className="text-ink-faint">· {p.n[s]} medições</span>
          </p>
        ))
      )}
    </div>
  );
}

export function Tendencia({ report, shiftFiltered, mode, onModeChange, onOpenSession }: { report: Report; shiftFiltered: boolean; mode: Mode; onModeChange: (m: Mode) => void; onOpenSession: (s: SessionSummary) => void }) {
  const effectiveMode: Mode = shiftFiltered ? "ordenha" : mode;
  const shifts = SHIFT_ORDER.filter((s) => report.trend.some((p) => p[s] !== null));
  const groupColors = [SHIFT_COLOR.manha, SHIFT_COLOR.tarde, SHIFT_COLOR.unica];
  const dailyGroups = report.groups
    .filter((g) => g.mean !== null)
    .slice(0, 3)
    .map((g, i) => ({ id: g.groupId, name: `${g.name} (${g.milkingsPerDay}×/dia)`, color: groupColors[i] }));
  const chartData = report.trend.map((p) => ({ ...p, ...Object.fromEntries(dailyGroups.map((g) => [`g_${g.id}`, p.byGroup[g.id] ?? null])) }));
  const byDate = new Map<string, SessionSummary[]>();
  for (const s of report.sessions) byDate.set(s.session.date, [...(byDate.get(s.session.date) ?? []), s]);

  if (report.trend.length === 0) {
    return (
      <SectionCard icon={TrendingUp} title="Evolução nos Controles">
        <EmptyState icon={<TrendingUp size={28} />} title="Nenhum Controle leiteiro neste filtro" hint="Amplie o período ou remova o filtro de Lote, Turno ou Animal." />
      </SectionCard>
    );
  }

  return (
    <div className="space-y-4">
      <SectionCard
        icon={TrendingUp}
        title="Evolução nos Controles"
        subtitle={<>Um ponto por data de Controle leiteiro, {rangeLabel(report.range)}. Datas sem Controle não aparecem — não são zero.</>}
        how={
          <>
            <p><strong className="text-ink font-medium">Média por ordenha</strong> — calculada para cada data e Turno separadamente:</p>
            <Formula>soma das Medições do Turno ÷ nº de Medições do Turno</Formula>
            <p><strong className="text-ink font-medium">Litros/dia médio</strong> — só entram Animais com todas as ordenhas do dia medidas (manhã + tarde no Lote de 2 ordenhas; única no Lote de 1):</p>
            <Formula>média, por Lote, de (soma das ordenhas do Animal no dia) entre Animais com dia completo</Formula>
            <p>Cada ponto é a média de quem foi medido naquela data. Se entram ou saem Animais, a linha pode mudar sem que nenhum Animal tenha mudado — para isso, veja “Último Controle × anterior” em Lotes, que compara os mesmos Animais.</p>
            <p>Estes números descrevem os Animais medidos. Não são a Produção diária da Fazenda, que é registrada à parte.</p>
          </>
        }
      >
        <div className="p-4 md:p-5">
          {!shiftFiltered && (
            <div className="mb-3">
              <Segmented
                ariaLabel="Métrica do gráfico"
                options={[
                  { value: "ordenha", label: "Por ordenha (Turnos)" },
                  { value: "dia", label: "Litros/dia" },
                ]}
                value={mode}
                onChange={onModeChange}
              />
            </div>
          )}
          <div className="h-60 md:h-72 -mx-1" role="img" aria-label={effectiveMode === "dia" ? "Gráfico de Litros/dia médio por data de Controle" : "Gráfico da média por ordenha em cada Turno por data de Controle"}>
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={chartData} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
                <CartesianGrid vertical={false} stroke="rgb(var(--ink) / 0.06)" />
                <XAxis dataKey="date" tickFormatter={formatDay} tickLine={false} axisLine={false} minTickGap={16} tick={{ fontSize: 11, fill: "rgb(var(--ink-faint))" }} />
                <YAxis width={44} tickLine={false} axisLine={false} domain={["auto", "auto"]} tick={{ fontSize: 11, fill: "rgb(var(--ink-faint))" }} tickFormatter={(v: number) => `${v} L`} />
                <Tooltip content={<TrendTooltip mode={effectiveMode} groups={dailyGroups} />} cursor={{ stroke: "rgb(var(--ink) / 0.15)" }} />
                {effectiveMode === "dia" ? (
                  dailyGroups.map((g) => (
                    <Line key={g.id} dataKey={`g_${g.id}`} name={g.name} stroke={g.color} strokeWidth={2} dot={{ r: 4, strokeWidth: 0, fill: g.color }} connectNulls={false} isAnimationActive={false} />
                  ))
                ) : (
                  shifts.map((s) => (
                    <Line key={s} dataKey={s} name={SHIFT_NAME[s]} stroke={SHIFT_COLOR[s]} strokeWidth={2} dot={{ r: 4, strokeWidth: 0, fill: SHIFT_COLOR[s] }} connectNulls={false} isAnimationActive={false} />
                  ))
                )}
              </LineChart>
            </ResponsiveContainer>
          </div>
          <div className="flex flex-wrap gap-x-4 gap-y-1 mt-2" aria-label="Legenda">
            {effectiveMode === "ordenha"
              ? shifts.map((s) => <ShiftTag key={s} shift={s} />)
              : dailyGroups.map((g) => (
                  <span key={g.id} className="inline-flex items-center gap-1.5 text-xs text-ink-soft">
                    <span aria-hidden className="inline-block size-2.5 rounded-full" style={{ background: g.color }} />
                    {g.name}
                  </span>
                ))}
          </div>
          <p className="text-xs text-ink-faint mt-2">
            {effectiveMode === "dia"
              ? "Litros por Animal por dia, somente dias completos, uma linha por Lote. Lote de 2 ordenhas soma manhã + tarde; não compare a altura das linhas entre Lotes."
              : "Litros por Medição. Manhã, tarde e ordenha única são linhas separadas: uma ordenha não equivale a um dia."}
          </p>
        </div>
      </SectionCard>

      <SectionCard icon={CalendarDays} title="Controles do período" subtitle="Toque em um Controle para ver cada Medição e quem ficou sem medição.">
        <ul className="divide-y divide-ink/5">
          {[...byDate.entries()].map(([date, list]) => (
            <li key={date}>
              <p className="px-4 md:px-5 pt-3 pb-1 text-xs font-semibold uppercase tracking-wide text-ink-faint">
                {formatWeekday(date)} · {formatLong(date)}
              </p>
              <ul>
                {list.map((s) => (
                  <li key={s.session.id}>
                    <RowButton onClick={() => onOpenSession(s)} label={`Abrir Controle ${s.groupName}, ${SHIFT_NAME[s.session.shift]}, ${formatLong(date)}`}>
                      <div className="flex items-center gap-3">
                        <div className="min-w-0 flex-1">
                          <p className="text-sm font-medium">{s.groupName} <span className="text-ink-faint font-normal">·</span> <ShiftTag shift={s.session.shift as MilkingShift} /></p>
                          <p className="text-xs text-ink-faint mt-0.5">
                            {s.records.length} medições
                            {s.expectedAnimalIds.length > 0
                              ? ` de ${s.expectedAnimalIds.length} esperadas (${pct((s.expectedAnimalIds.length - s.missingAnimalIds.length) / s.expectedAnimalIds.length)})`
                              : " · sem Lotação registrada na data"}
                            {s.session.status === "em_andamento" && " · em andamento"}
                          </p>
                        </div>
                        <div className="text-right shrink-0">
                          <Liters value={s.mean === null ? null : Math.round(s.mean * 10) / 10} suffix="média" className="text-sm font-semibold" />
                          <p className="text-xs text-ink-faint tnum">{s.min !== null && `${formatLiters(s.min)} – ${formatLiters(s.max!)}`}</p>
                        </div>
                      </div>
                    </RowButton>
                  </li>
                ))}
              </ul>
            </li>
          ))}
        </ul>
      </SectionCard>
    </div>
  );
}
