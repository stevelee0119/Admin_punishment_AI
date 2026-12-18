import React from 'react';
import ReactDOM from 'react-dom/client';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { HashRouter } from 'react-router-dom';
import { App } from './App';
import { ErrorBoundary } from './components/ErrorBoundary';
import { watchErrors } from './lib/clientError';
import './styles/app.css';
import './styles/workbench.css';

const qc = new QueryClient({
  defaultOptions: {
    queries: { retry: 1, refetchOnWindowFocus: false, staleTime: 5_000 },
    mutations: { retry: 0 },
  },
});

watchErrors();

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <QueryClientProvider client={qc}>
      {/* 로컬 번들(app://)에서 동작하도록 HashRouter를 쓴다. 경로는 PRD §3.1과 같다. */}
      <HashRouter>
        <ErrorBoundary full><App /></ErrorBoundary>
      </HashRouter>
    </QueryClientProvider>
  </React.StrictMode>,
);
