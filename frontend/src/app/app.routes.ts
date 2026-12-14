import { Routes } from '@angular/router';

export const routes: Routes = [
  {
    path: '',
    loadComponent: () => import('./features/medicion/medicion.page').then((m) => m.MedicionPage),
  },
];
