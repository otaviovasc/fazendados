import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, CircleDollarSign, ClipboardList, Droplets, LineChart as LineIcon, Truck, Wheat } from "lucide-react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { FarmState } from "../../domain/types";
import { addDays, formatDay, formatLong, today } from "../../lib/dates";
import { formatCents, formatLiters } from "../../lib/format";
import { feedBalance, useFarm } from "../../state/store";
import { Button, Card, EmptyState } from "../../components/ui";
import { Segmented } from "./Segmented";
import { HowCalculated, Metric, Formula, rangeLabel, signedLiters } from "./relatorio/parts";
import { analiseTabPath } from "./routes";

type Period = "30" | "90" | "tudo";

const COLOR_PRODUCAO = "rgb(var(--shift-manha))";
const COLOR_COLETA = "rgb(var(--shift-tarde))";

function firstFactDate(state: FarmState): string | null {
  const dates = [
    ...state.productions.map((p) => p.date),
    ...state.collections.map((c) => c.date),
    ...state.sessions.map((s) => s.date),
    ...state.financialEntries.flatMap((f) => (f.settledAt ? [f.settledAt] : [])),
  ].sort();
  return dates[0] ?? null;
}

function lastMilkDate(state: FarmState): string | null {
  const dates = [...state.productions.map((p) => p.date), ...state.collections.map((c) => c.date), ...state.sessions.map((s) => s.date)].sort();
  return dates[dates.length - 1] ?? null;
}

const r1 = (v: number) => Math.round(v * 10) / 10;

export function VisaoGeral() {
  const { state } = useFarm();
  const [period, setPeriod] = useState<Period>("30");
  const end = today();
  const start = period === "tudo" ? firstFactDate(state) ?? end : addDays(end, -Number(period) + 1);
  const totalDays = Math.round((Date.parse(`${end}T12:00:00Z`) - Date.parse(`${start}T12:00:00Z`)) / 86_400_000) + 1;
  const inRange = (d: string) => d >= start && d <= end;

  const data = useMemo(() => {
    const productions = state.productions.filter((p) => inRange(p.date));
    const collections = state.collections.filter((c) => inRange(c.date));
    const sessions = state.sessions.filter((s) => inRange(s.date));
    const sessionIds = new Set(sessions.map((s) => s.id));
    const measurements = state.measurements.filter((m) => sessionIds.has(m.sessionId));
    const settled = state.financialEntries.filter((f) => f.settledAt && inRange(f.settledAt));

    const productionByDay = new Map(productions.map((p) => [p.date, p.liters]));
    const collectionByDay = new Map<string, number>();
    for (const c of collections) collectionByDay.set(c.date, (collectionByDay.get(c.date) ?? 0) + c.liters);

    // Diferença observada só nos dias com os dois registros: dias com só um lado não se comparam.
    const bothDays = [...productionByDay.keys()].filter((d) => collectionByDay.has(d)).sort();
    const bothProduction = bothDays.reduce((acc, d) => acc + productionByDay.get(d)!, 0);
    const bothCollection = bothDays.reduce((acc, d) => acc + collectionByDay.get(d)!, 0);

    const days = [...new Set([...productionByDay.keys(), ...collectionByDay.keys()])].sort();
    const chart = days.map((date) => ({
      date,
      producao: productionByDay.get(date) ?? null,
      coleta: collectionByDay.has(date) ? r1(collectionByDay.get(date)!) : null,
    }));

    return {
      productions,
      collections,
      sessions,
      measurements,
      settled,
      productionMean: productions.length ? productions.reduce((a, p) => a + p.liters, 0) / productions.length : null,
      collectionTotal: collections.reduce((a, c) => a + c.liters, 0),
      bothDays,
      bothProduction,
      bothCollection,
      cash: settled.reduce((a, f) => a + (f.kind === "receita" ? f.amountCents : -f.amountCents), 0),
      controlDays: new Set(sessions.map((s) => s.date)).size,
      chart,
    };
  }, [state, start, end]);

  const noFeed = state.feedItems.filter((item) => feedBalance(state, item.id) <= 0);
  const lastMilk = lastMilkDate(state);
  const empty = data.productions.length + data.collections.length + data.sessions.length + data.settled.length === 0;

  return (
    <section className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold tracking-tight">Resumo da Fazenda</h2>
          <p className="text-sm text-ink-soft">{rangeLabel({ start, end })}</p>
        </div>
        <Segmented
          ariaLabel="Período do resumo"
          options={[
            { value: "30", label: "30 dias" },
            { value: "90", label: "90 dias" },
            { value: "tudo", label: "Tudo" },
          ]}
          value={period}
          onChange={setPeriod}
        />
      </div>

      {empty ? (
        <Card>
          <EmptyState
            icon={<LineIcon size={28} />}
            title="Nada registrado neste período"
            hint={lastMilk ? `O último registro de leite é de ${formatLong(lastMilk)}.` : "Registre Produção diária, Controle leiteiro ou Coleta para começar."}
            action={period !== "tudo" && lastMilk ? <Button variant="secondary" onClick={() => setPeriod("tudo")}>Ver todo o histórico</Button> : undefined}
          />
        </Card>
      ) : (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            <Metric
              label="Produção diária média"
              nature="calculado"
              value={data.productionMean === null ? "—" : formatLiters(r1(data.productionMean))}
              detail={`média de ${data.productions.length} ${data.productions.length === 1 ? "dia registrado" : "dias registrados"}, de ${totalDays} no período`}
              formula={<Formula>soma das Produções diárias ÷ dias com Produção registrada</Formula>}
            />
            <Metric
              label="Coletado pelo laticínio"
              nature="medido"
              value={data.collections.length ? formatLiters(r1(data.collectionTotal)) : "—"}
              detail={`${data.collections.length} ${data.collections.length === 1 ? "Coleta" : "Coletas"} no período`}
              formula={<Formula>soma dos litros de todas as Coletas do período</Formula>}
            />
            <Metric
              label="Produção − Coleta"
              nature="calculado"
              value={data.bothDays.length ? signedLiters(r1(data.bothProduction - data.bothCollection)) : "—"}
              detail={data.bothDays.length ? `nos ${data.bothDays.length} dias com os dois registros` : "nenhum dia com Produção e Coleta ao mesmo tempo"}
              formula={
                <>
                  <Formula>Σ Produção diária − Σ Coleta, somente nos dias com os dois registros</Formula>
                  <p className="mt-1">É uma diferença observada: o registro não explica a causa.</p>
                </>
              }
            />
            <Metric
              label="Resultado de caixa"
              nature="calculado"
              value={formatCents(data.cash)}
              detail={`${data.settled.length} lançamentos liquidados · não é lucro`}
              formula={<Formula>Receitas liquidadas − Despesas liquidadas no período</Formula>}
            />
          </div>

          <Card className="overflow-hidden">
            <div className="p-4 md:p-5">
              <div className="flex items-start gap-3 mb-3">
                <Droplets size={18} className="text-pasture-600 mt-0.5" />
                <div>
                  <h3 className="font-semibold">Leite da Fazenda por dia</h3>
                  <p className="text-xs text-ink-soft">Produção diária registrada e litros coletados. Dia sem registro aparece como interrupção, nunca como zero.</p>
                </div>
              </div>
              {data.chart.length === 0 ? (
                <EmptyState title="Sem Produção diária ou Coleta no período" hint="Os Controles leiteiros têm um relatório próprio na aba Produção individual." />
              ) : (
                <>
                  <div className="h-56 md:h-64 -mx-1">
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={data.chart} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
                        <CartesianGrid vertical={false} stroke="rgb(var(--ink) / 0.06)" />
                        <XAxis dataKey="date" tickFormatter={formatDay} tickLine={false} axisLine={false} minTickGap={24} tick={{ fontSize: 11, fill: "rgb(var(--ink-faint))" }} />
                        <YAxis width={48} tickLine={false} axisLine={false} domain={["auto", "auto"]} tick={{ fontSize: 11, fill: "rgb(var(--ink-faint))" }} tickFormatter={(v: number) => `${Math.round(v)}`} />
                        <Tooltip
                          formatter={(value, name) => [typeof value === "number" ? formatLiters(value) : "sem registro", name]}
                          labelFormatter={(label) => formatLong(String(label))}
                          contentStyle={{ borderRadius: 12, border: "1px solid rgb(var(--ink) / 0.1)", background: "rgb(var(--paper-card))", fontSize: 12 }}
                        />
                        <Line dataKey="producao" name="Produção diária" stroke={COLOR_PRODUCAO} strokeWidth={2} dot={{ r: 3, strokeWidth: 0, fill: COLOR_PRODUCAO }} connectNulls={false} isAnimationActive={false} />
                        <Line dataKey="coleta" name="Coleta" stroke={COLOR_COLETA} strokeWidth={2} dot={{ r: 3, strokeWidth: 0, fill: COLOR_COLETA }} connectNulls={false} isAnimationActive={false} />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                  <div className="flex flex-wrap gap-4 mt-2 text-xs text-ink-soft">
                    <span className="inline-flex items-center gap-1.5"><span className="size-2.5 rounded-full" style={{ background: COLOR_PRODUCAO }} />Produção diária ({data.productions.length} dias)</span>
                    <span className="inline-flex items-center gap-1.5"><span className="size-2.5 rounded-full" style={{ background: COLOR_COLETA }} />Coleta ({data.collections.length})</span>
                  </div>
                </>
              )}
            </div>
            <HowCalculated label="Por que a soma dos Controles não aparece aqui">
              <p>O Controle leiteiro mede alguns Animais em um Turno; a Produção diária é o volume da Fazenda inteira no dia. Somar Medições individuais não reproduz a Produção diária, então os dois não dividem o mesmo gráfico.</p>
            </HowCalculated>
          </Card>

          <div className="grid lg:grid-cols-2 gap-4">
            <Card className="p-4 md:p-5 flex flex-col">
              <div className="flex items-start gap-3">
                <ClipboardList size={18} className="text-pasture-600 mt-0.5" />
                <div>
                  <h3 className="font-semibold">Controle leiteiro</h3>
                  <p className="text-sm text-ink-soft mt-1">
                    {data.sessions.length === 0
                      ? "Nenhum Controle no período."
                      : `${data.sessions.length} sessões em ${data.controlDays} ${data.controlDays === 1 ? "dia" : "dias"}, com ${data.measurements.length} Medições individuais.`}
                  </p>
                  <p className="text-xs text-ink-faint mt-1">Evolução por Turno, comparação de Lotes e Animais, lacunas e registros ficam na aba Produção individual.</p>
                </div>
              </div>
              <Link to={analiseTabPath("producao-individual")} className="mt-4 inline-flex items-center gap-1.5 min-h-[44px] text-sm font-semibold text-pasture-700">
                Abrir Produção individual <ArrowRight size={15} />
              </Link>
            </Card>

            <Card className="p-4 md:p-5">
              <div className="flex items-start gap-3">
                {noFeed.length ? <Wheat size={18} className="text-pasture-600 mt-0.5" /> : <Truck size={18} className="text-pasture-600 mt-0.5" />}
                <div className="min-w-0">
                  <h3 className="font-semibold">Estoque de alimentos</h3>
                  {noFeed.length === 0 ? (
                    <p className="text-sm text-ink-soft mt-1">Todos os Alimentos têm saldo positivo.</p>
                  ) : (
                    <>
                      <p className="text-sm text-ink-soft mt-1">
                        {noFeed.length === 1 ? "1 Alimento está" : `${noFeed.length} Alimentos estão`} com saldo zero ou negativo: {noFeed.map((f) => f.name).join(", ")}.
                      </p>
                      <p className="text-xs text-ink-faint mt-1">Saldo = entradas − Tratos registrados. Confira antes do próximo Trato.</p>
                    </>
                  )}
                  <Link to="/estoque" className="mt-3 inline-flex items-center gap-1.5 min-h-[44px] text-sm font-semibold text-pasture-700">
                    Ver estoque <ArrowRight size={15} />
                  </Link>
                </div>
              </div>
            </Card>
          </div>

          <Card className="p-4 md:p-5 flex items-start gap-3">
            <CircleDollarSign size={18} className="text-pasture-600 mt-0.5 shrink-0" />
            <div className="text-sm text-ink-soft space-y-1">
              <p className="font-semibold text-ink">Como ler estes números</p>
              <p>Produção diária, Coleta e Controle leiteiro são registros independentes: um não preenche nem corrige o outro.</p>
              <p>Médias usam só os dias com registro. Dia sem registro não vira zero e aparece como interrupção nos gráficos.</p>
              <p>Resultado de caixa conta apenas lançamentos já liquidados (recebidos ou pagos).</p>
            </div>
          </Card>
        </>
      )}
    </section>
  );
}
