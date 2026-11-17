export const ANALISE_TABS = [
  { to: "geral", label: "Visão geral" },
  { to: "producao-individual", label: "Produção individual" },
] as const;

export type AnaliseTab = (typeof ANALISE_TABS)[number]["to"];

export function analiseTabPath(tab: AnaliseTab): string {
  return `/analise/${tab}`;
}
