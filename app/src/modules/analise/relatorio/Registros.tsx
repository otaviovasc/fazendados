import { animalLabel } from "../../../domain/animalIdentity";
import { useMemo, useState } from "react";
import { Download, Search, Table2 } from "lucide-react";
import type { FarmState } from "../../../domain/types";
import { Button, EmptyState, inputCls } from "../../../components/ui";
import { formatDay, formatWeekday } from "../../../lib/dates";
import { formatLiters } from "../../../lib/format";
import { SHIFT_NAME, recordsToCsv, type Report } from "./report";
import { SectionCard, ShiftDot, ShowMore, useShowMore } from "./parts";

function normalize(text: string) {
  return text.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
}

export function Registros({ report, state }: { report: Report; state: FarmState }) {
  const [query, setQuery] = useState("");
  const page = useShowMore(50);
  const groupNames = useMemo(() => new Map(state.groups.map((g) => [g.id, g.name])), [state.groups]);
  const outlierIds = useMemo(() => new Set(report.outliers.map((o) => o.record.id)), [report.outliers]);

  const rows = useMemo(() => {
    const q = normalize(query.trim());
    if (!q) return report.records;
    return report.records.filter((r) => normalize(r.animalName).includes(q) || normalize(animalLabel({ name: r.animalName, tag: r.animalTag })).includes(q));
  }, [report.records, query]);

  const download = () => {
    const csv = recordsToCsv(rows, groupNames);
    const blob = new Blob([`﻿${csv}`], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `medicoes-${report.range.start}-a-${report.range.end}.csv`;
    link.click();
    URL.revokeObjectURL(url);
  };

  return (
    <SectionCard
      icon={Table2}
      title="Registros"
      subtitle={<>Cada Medição individual confirmada que alimenta este relatório, exatamente como registrada. São {report.records.length} Medições nos filtros atuais.</>}
      action={
        <Button variant="secondary" onClick={download} disabled={rows.length === 0} className="shrink-0 !px-3" aria-label="Baixar registros em CSV">
          <Download size={16} />
          <span className="hidden sm:inline">CSV</span>
        </Button>
      }
    >
      <div className="px-4 md:px-5 py-3 border-b border-ink/5">
        <div className="relative max-w-sm">
          <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-ink-faint" aria-hidden />
          <input type="search" value={query} onChange={(e) => { setQuery(e.target.value); page.reset(); }} placeholder="Buscar Animal nesta lista" aria-label="Buscar Animal nos registros" className={`${inputCls} pl-9`} />
        </div>
        {query && <p className="text-xs text-ink-faint mt-1.5">{rows.length} de {report.records.length} Medições</p>}
      </div>
      {rows.length === 0 ? (
        <EmptyState icon={<Table2 size={28} />} title="Nenhuma Medição para mostrar" hint={query ? "Nenhum Animal com esse nome nos filtros atuais." : "Não há Medições individuais nos filtros atuais."} />
      ) : (
        <>
          <div className="hidden md:grid grid-cols-[7rem_6rem_9rem_1fr_6rem] gap-3 px-5 py-2 text-xs text-ink-faint border-b border-ink/5">
            <span>Data</span><span>Lote</span><span>Turno</span><span>Animal</span><span className="text-right">Litros</span>
          </div>
          <ul className="divide-y divide-ink/5">
            {rows.slice(0, page.limit).map((r) => (
              <li key={r.id} className="px-4 md:px-5 py-2.5 grid grid-cols-[1fr_auto] md:grid-cols-[7rem_6rem_9rem_1fr_6rem] gap-x-3 items-center text-sm">
                <span className="hidden md:block tnum text-ink-soft">{formatWeekday(r.date)} {formatDay(r.date)}</span>
                <span className="hidden md:block text-ink-soft">{r.groupName}</span>
                <span className="hidden md:flex items-center gap-1.5 text-ink-soft"><ShiftDot shift={r.shift} />{SHIFT_NAME[r.shift]}</span>
                <div className="min-w-0">
                  <p className="font-medium truncate">{animalLabel({ name: r.animalName, tag: r.animalTag })}</p>
                  <p className="md:hidden text-xs text-ink-faint flex items-center gap-1.5">
                    <span className="tnum">{formatDay(r.date)}</span> · {r.groupName} · <ShiftDot shift={r.shift} />{SHIFT_NAME[r.shift]}
                  </p>
                  {(r.assignedGroupId !== r.groupId || outlierIds.has(r.id) || r.sessionStatus === "em_andamento") && (
                    <p className="text-[11px] text-ink-faint">
                      {[
                        r.assignedGroupId === null ? "sem Lotação na data" : r.assignedGroupId !== r.groupId ? `Lotação em ${groupNames.get(r.assignedGroupId) ?? "outro Lote"}` : null,
                        outlierIds.has(r.id) ? "fora do padrão do Animal" : null,
                        r.sessionStatus === "em_andamento" ? "Controle em andamento" : null,
                      ].filter(Boolean).join(" · ")}
                    </p>
                  )}
                </div>
                <span className="tnum font-semibold text-right">{formatLiters(r.liters)}</span>
              </li>
            ))}
          </ul>
          <ShowMore shown={Math.min(page.limit, rows.length)} total={rows.length} onMore={page.more} />
        </>
      )}
    </SectionCard>
  );
}
