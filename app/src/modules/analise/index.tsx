import { NavLink, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { PageHeader } from "../../components/ui";
import { VisaoGeral } from "./VisaoGeral";
import RelatorioProducao from "./relatorio";
import { ANALISE_TABS, analiseTabPath } from "./routes";

export default function AnalisePage() {
  const { search } = useLocation();
  return (
    <div>
      <PageHeader title="Análise" subtitle="O que os registros mostram — com período, amostra e cálculo sempre à vista." />

      <nav aria-label="Abas da Análise" className="flex gap-2 overflow-x-auto mb-5 -mx-1 px-1">
        {ANALISE_TABS.map((t) => (
          <NavLink
            key={t.to}
            to={analiseTabPath(t.to)}
            className={({ isActive }) =>
              `shrink-0 rounded-full px-4 min-h-[44px] inline-flex items-center text-sm font-medium transition ${
                isActive ? "bg-pasture-600 text-white" : "bg-paper-card border border-ink/5 text-ink-soft hover:bg-pasture-100"
              }`
            }
          >
            {t.label}
          </NavLink>
        ))}
      </nav>

      <Routes>
        <Route index element={<Navigate to={`${analiseTabPath("geral")}${search}`} replace />} />
        <Route path="geral" element={<VisaoGeral />} />
        <Route path="producao-individual" element={<RelatorioProducao />} />
        <Route path="*" element={<Navigate to={analiseTabPath("geral")} replace />} />
      </Routes>
    </div>
  );
}
