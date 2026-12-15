import {
  Activity,
  BarChart3,
  BookOpen,
  FlaskConical,
  Globe2,
  LayoutDashboard,
  ListOrdered,
  Settings,
  ShieldAlert,
  Sparkles,
  type LucideIcon,
} from 'lucide-react';

export interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  /** Aparece na barra inferior do celular. */
  primary?: boolean;
}

export const NAV: NavItem[] = [
  { to: '/', label: 'Visão Geral', icon: LayoutDashboard, primary: true },
  { to: '/mercado', label: 'Mercado', icon: ListOrdered, primary: true },
  { to: '/graficos', label: 'Gráficos', icon: BarChart3, primary: true },
  { to: '/radar', label: 'Radar IA', icon: Sparkles, primary: true },
  { to: '/macro', label: 'Macro', icon: Globe2 },
  { to: '/risco', label: 'Risco', icon: ShieldAlert },
  { to: '/backtesting', label: 'Backtesting', icon: FlaskConical },
  { to: '/diario', label: 'Diário', icon: BookOpen },
  { to: '/configuracoes', label: 'Configurações', icon: Settings },
];

export const BRAND_ICON = Activity;
