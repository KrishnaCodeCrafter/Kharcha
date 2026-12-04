import { Routes } from '@angular/router';

import { HealthStatus } from './features/health/health-status';

export const routes: Routes = [
  // Temporary landing page (Task 1). Replaced by the /auth and /app route trees in Task 7.
  { path: '', component: HealthStatus },
  { path: '**', redirectTo: '' },
];
