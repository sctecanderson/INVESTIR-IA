import { Route, Routes } from 'react-router-dom';
import { AppShell } from '@/components/layout/AppShell';
import { ChartsPage } from '@/modules/charts/ChartsPage';
import { MarketWatchPage } from '@/modules/market/MarketWatchPage';
import { OverviewPage } from '@/modules/overview/OverviewPage';
import { BacktestingPage, MacroPage, RiskPage } from '@/modules/placeholders';
import { JournalPage } from '@/modules/journal/JournalPage';
import { RadarPage } from '@/modules/radar/RadarPage';
import { SettingsPage } from '@/modules/settings/SettingsPage';

export function App() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<OverviewPage />} />
        <Route path="mercado" element={<MarketWatchPage />} />
        <Route path="graficos" element={<ChartsPage />} />
        <Route path="radar" element={<RadarPage />} />
        <Route path="macro" element={<MacroPage />} />
        <Route path="risco" element={<RiskPage />} />
        <Route path="backtesting" element={<BacktestingPage />} />
        <Route path="diario" element={<JournalPage />} />
        <Route path="configuracoes" element={<SettingsPage />} />
        <Route path="*" element={<OverviewPage />} />
      </Route>
    </Routes>
  );
}
