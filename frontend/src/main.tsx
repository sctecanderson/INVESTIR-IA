import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import { App } from '@/app/App';
import { DATA_SOURCE } from '@/data';
import { LiveProvider } from '@/data/live';
import '@/styles/index.css';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <LiveProvider enabled={DATA_SOURCE === 'api'}>
        <App />
      </LiveProvider>
    </BrowserRouter>
  </StrictMode>,
);
