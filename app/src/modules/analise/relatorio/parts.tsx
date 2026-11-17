import { useState, type ReactNode } from "react";
import { ChevronDown, type LucideIcon } from "lucide-react";
import type { MilkingShift } from "../../../domain/types";
import { formatLiters } from "../../../lib/format";
import { formatDay, formatLong } from "../../../lib/dates";
import { Card } from "../../../components/ui";
import { SHIFT_NAME, type Range } from "./report";

export const SHIFT_COLOR: Record<MilkingShift, string> = {
  manha: "rgb(var(--shift-manha))",
  tarde: "rgb(var(--shift-tarde))",
  unica: "rgb(var(--shift-unica))",
};

/** Litros ou "sem medição" — nunca zero no lugar da ausência. */
export function Liters({ value, suffix, className = "" }: { value: number | null; suffix?: string; className?: string }) {
  if (value === null) return <span className="text-ink-faint italic text-sm">sem medição</span>;
  return (
    <span className={`tnum ${className}`}>
      {formatLiters(value)}
      {suffix && <span className="text-ink-faint font-normal text-xs"> {suffix}</span>}
    </span>
  );
}

export function pct(ratio: number | null): string {
  return ratio === null ? "—" : `${Math.round(ratio * 100)}%`;
}

export function signedLiters(value: number): string {
  return `${value > 0 ? "+" : value < 0 ? "−" : ""}${formatLiters(Math.abs(value))}`;
}

export function signedPct(ratio: number): string {
  const v = Math.round(ratio * 100);
  return `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v)}%`;
}

export function rangeLabel(range: Range): string {
  return range.start === range.end ? formatLong(range.start) : `${formatLong(range.start)} a ${formatLong(range.end)}`;
}

export function datesLabel(dates: string[]): string {
  if (dates.length === 0) return "—";
  if (dates.length === 1) return formatDay(dates[0]);
  return `${formatDay(dates[0])} a ${formatDay(dates[dates.length - 1])} (${dates.length} dias)`;
}

export function ShiftDot({ shift }: { shift: MilkingShift }) {
  return <span aria-hidden className="inline-block size-2.5 rounded-full shrink-0" style={{ background: SHIFT_COLOR[shift] }} />;
}

export function ShiftTag({ shift }: { shift: MilkingShift }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-xs text-ink-soft">
      <ShiftDot shift={shift} />
      {SHIFT_NAME[shift]}
    </span>
  );
}

/** Natureza do número: medido (registro) ou calculado (derivado). */
export function NatureTag({ kind }: { kind: "medido" | "calculado" }) {
  return kind === "medido" ? (
    <span className="rounded-full bg-pasture-100 text-pasture-700 px-2 py-0.5 text-[11px] font-medium">medido</span>
  ) : (
    <span className="rounded-full bg-ink/5 text-ink-soft px-2 py-0.5 text-[11px] font-medium">calculado</span>
  );
}

/** Bloco "Como chegamos aqui": fórmula, período, amostra. */
export function HowCalculated({ children, label = "Como é calculado" }: { children: ReactNode; label?: string }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="border-t border-ink/5">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="w-full flex items-center justify-between px-4 md:px-5 min-h-[44px] text-sm font-medium text-ink-soft hover:text-ink transition"
      >
        {label}
        <ChevronDown size={16} className={`transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open && <div className="px-4 md:px-5 pb-4 text-sm text-ink-soft space-y-2 leading-relaxed">{children}</div>}
    </div>
  );
}

export function Formula({ children }: { children: ReactNode }) {
  return <p className="rounded-lg bg-paper-sunken px-3 py-2 font-mono text-xs text-ink leading-relaxed">{children}</p>;
}

/** Indicador do resumo com a fórmula acessível em um toque. */
export function Metric({
  label,
  value,
  detail,
  nature,
  formula,
}: {
  label: string;
  value: ReactNode;
  detail: ReactNode;
  nature: "medido" | "calculado";
  formula: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  return (
    <Card className="p-3.5 md:p-4 flex flex-col">
      <div className="flex items-start justify-between gap-2">
        <p className="text-xs font-medium text-ink-soft leading-snug">{label}</p>
        <NatureTag kind={nature} />
      </div>
      <p className="tnum text-xl md:text-2xl font-semibold mt-2 leading-none">{value}</p>
      <p className="text-xs text-ink-faint mt-1.5 leading-snug">{detail}</p>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="mt-auto pt-2 -mb-2 min-h-[36px] text-left text-xs font-medium text-pasture-700"
      >
        {open ? "Ocultar fórmula" : "Ver fórmula"}
      </button>
      {open && <div className="mt-2 text-xs text-ink-soft">{formula}</div>}
    </Card>
  );
}

export function SectionCard({
  icon: Icon,
  title,
  subtitle,
  children,
  how,
  action,
}: {
  icon: LucideIcon;
  title: string;
  subtitle?: ReactNode;
  children: ReactNode;
  how?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <Card className="overflow-hidden">
      <div className="p-4 md:p-5 border-b border-ink/5 flex items-start gap-3">
        <Icon size={18} className="text-pasture-600 shrink-0 mt-0.5" />
        <div className="min-w-0 flex-1">
          <h3 className="font-semibold">{title}</h3>
          {subtitle && <p className="text-xs text-ink-soft mt-0.5 leading-relaxed">{subtitle}</p>}
        </div>
        {action}
      </div>
      {children}
      {how && <HowCalculated>{how}</HowCalculated>}
    </Card>
  );
}

/** Linha tocável de lista (substitui tabela horizontal no celular). */
export function RowButton({ onClick, children, label }: { onClick: () => void; children: ReactNode; label: string }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      className="w-full text-left px-4 md:px-5 py-3 min-h-[44px] hover:bg-ink/[0.03] active:bg-ink/[0.05] transition"
    >
      {children}
    </button>
  );
}

/** Paginação simples: mostra N e oferece "mostrar mais". */
export function useShowMore(step = 30) {
  const [limit, setLimit] = useState(step);
  return {
    limit,
    more: () => setLimit((v) => v + step),
    reset: () => setLimit(step),
  };
}

export function ShowMore({ shown, total, onMore }: { shown: number; total: number; onMore: () => void }) {
  if (shown >= total) return null;
  return (
    <div className="border-t border-ink/5 p-2">
      <button type="button" onClick={onMore} className="w-full min-h-[44px] rounded-xl text-sm font-medium text-pasture-700 hover:bg-pasture-100 transition">
        Mostrar mais ({total - shown} restantes)
      </button>
    </div>
  );
}
