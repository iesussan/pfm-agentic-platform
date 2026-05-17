import { Routes } from '@angular/router';
import { authGuard } from './guards/auth.guard';

export const routes: Routes = [
  {
    path: 'login',
    loadComponent: () =>
      import('./components/login-component/login-component').then((m) => m.LoginComponent),
  },
  {
    path: 'app',
    canActivate: [authGuard],
    loadComponent: () => import('./components/app-shell/app-shell').then((m) => m.AppShell),
    children: [
      {
        path: '',
        loadComponent: () =>
          import('./components/dashboard-page/dashboard-page').then((m) => m.DashboardPage),
      },
      {
        path: 'pdfs',
        loadComponent: () => import('./components/pdfs-page/pdfs-page').then((m) => m.PdfsPage),
      },
      {
        path: 'analysis/:pdfId',
        loadComponent: () =>
          import('./components/analysis-page/analysis-page').then((m) => m.AnalysisPage),
      },
    ],
  },
  // Root '' → '/login' (no '/app') — evita race con authGuard durante MSAL
  // callback en `/?code=...`. AuthService.initialize captura el token y
  // navega explícitamente a /app cuando setSession ocurre.
  { path: '', pathMatch: 'full', redirectTo: 'login' },
  { path: '**', redirectTo: 'login' },
];
