import { useState } from 'react';
import { NavLink, Outlet, useLocation } from 'react-router-dom';
import { FlaskConical, MoreHorizontal, X } from 'lucide-react';
import { cx } from '@/components/ui/primitives';
import { BRAND_ICON, NAV } from './nav';
import { LiveBanner } from './LiveBanner';

export function DataSourceBanner({ variant = 'demo' }: { variant?: 'demo' | 'journal' }) {
  return (
    <div
      role="note"
      className="flex items-center justify-center gap-2 border-b border-warn/40 bg-warn/10 px-3 py-1.5 text-center text-xs text-[#FBBF24]"
    >
      <FlaskConical className="h-3.5 w-3.5 shrink-0" aria-hidden />
      {variant === 'journal' ? (
        <span>
          <strong>REGISTRO MANUAL E SIMULADO</strong> — operações digitadas por você, sem corretora
          e sem envio de ordens. Os indicadores vêm apenas dos seus registros.
        </span>
      ) : (
        <span>
          <strong>DADOS FICTÍCIOS</strong> — ambiente de demonstração. Nenhuma cotação real e
          nenhuma ordem é enviada.
        </span>
      )}
    </div>
  );
}

function Brand({ compact = false }: { compact?: boolean }) {
  const Icon = BRAND_ICON;
  return (
    <div className="flex items-center gap-2">
      <span className="flex h-8 w-8 items-center justify-center rounded bg-primary/15 text-primary">
        <Icon className="h-4 w-4" aria-hidden />
      </span>
      {!compact && (
        <div className="leading-tight">
          <div className="text-sm font-semibold">Dinho</div>
          <div className="text-[11px] text-subtle">INVESTIR-IA</div>
        </div>
      )}
    </div>
  );
}

const linkCls = ({ isActive }: { isActive: boolean }) =>
  cx(
    'flex items-center gap-3 rounded px-3 py-2 text-sm transition-colors',
    isActive ? 'bg-primary/10 text-primary' : 'text-subtle hover:bg-elevated hover:text-ink',
  );

export function AppShell() {
  const [more, setMore] = useState(false);
  const { pathname } = useLocation();
  const primary = NAV.filter((n) => n.primary);
  const moreActive = NAV.some((n) => !n.primary && n.to === pathname);

  return (
    <div className="flex h-full flex-col">
      <DataSourceBanner variant={pathname === '/diario' ? 'journal' : 'demo'} />
      <LiveBanner />
      <div className="flex min-h-0 flex-1">
        {/* Sidebar fixa: ícones no tablet, completa no desktop */}
        <aside className="hidden w-16 shrink-0 flex-col gap-1 border-r border-line bg-surface p-2 md:flex lg:w-56 lg:p-3">
          <div className="mb-3 px-1 lg:px-2">
            <span className="lg:hidden">
              <Brand compact />
            </span>
            <span className="hidden lg:block">
              <Brand />
            </span>
          </div>
          <nav aria-label="Módulos" className="flex flex-col gap-1">
            {NAV.map(({ to, label, icon: Icon }) => (
              <NavLink
                key={to}
                to={to}
                end={to === '/'}
                className={linkCls}
                title={label}
                aria-label={label}
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden />
                <span className="hidden lg:inline">{label}</span>
              </NavLink>
            ))}
          </nav>
          <p className="mt-auto hidden px-2 text-[11px] leading-4 text-muted lg:block">
            Apoio à decisão. Sem execução de ordens. Toda decisão exige autorização humana.
          </p>
        </aside>

        <main className="min-w-0 flex-1 overflow-y-auto pb-20 md:pb-0">
          <div className="mx-auto max-w-[1600px] p-3 sm:p-4 lg:p-5">
            <Outlet />
          </div>
        </main>
      </div>

      {/* Navegação compacta (celular) */}
      <nav
        aria-label="Navegação principal"
        className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-5 border-t border-line bg-surface md:hidden"
      >
        {primary.map(({ to, label, icon: Icon }) => (
          <NavLink
            key={to}
            to={to}
            end={to === '/'}
            className={({ isActive }) =>
              cx(
                'flex flex-col items-center gap-0.5 py-2 text-[11px]',
                isActive ? 'text-primary' : 'text-subtle',
              )
            }
          >
            <Icon className="h-5 w-5" aria-hidden />
            {label}
          </NavLink>
        ))}
        <button
          onClick={() => setMore(true)}
          aria-haspopup="dialog"
          className={cx(
            'flex flex-col items-center gap-0.5 py-2 text-[11px]',
            moreActive ? 'text-primary' : 'text-subtle',
          )}
        >
          <MoreHorizontal className="h-5 w-5" aria-hidden />
          Mais
        </button>
      </nav>

      {more && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Mais módulos"
          className="fixed inset-0 z-40 md:hidden"
        >
          <button
            aria-label="Fechar"
            className="absolute inset-0 bg-black/60"
            onClick={() => setMore(false)}
          />
          <div className="absolute inset-x-0 bottom-0 rounded-t-xl border-t border-line bg-surface p-4">
            <div className="mb-2 flex items-center justify-between">
              <h2 className="text-sm font-semibold">Mais módulos</h2>
              <button
                onClick={() => setMore(false)}
                aria-label="Fechar menu"
                className="p-1 text-subtle"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <div className="grid grid-cols-2 gap-1">
              {NAV.filter((n) => !n.primary).map(({ to, label, icon: Icon }) => (
                <NavLink key={to} to={to} className={linkCls} onClick={() => setMore(false)}>
                  <Icon className="h-4 w-4" aria-hidden />
                  {label}
                </NavLink>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
