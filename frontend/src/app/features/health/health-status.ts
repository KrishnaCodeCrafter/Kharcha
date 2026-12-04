import { ChangeDetectionStrategy, Component, inject, OnInit, signal } from '@angular/core';

import { ApiService } from '../../core/api/api.service';

type HealthState = 'checking' | 'ok' | 'error';

/** Temporary landing page proving frontend <-> backend connectivity (Task 1). Replaced by auth routes in Task 7. */
@Component({
  selector: 'app-health-status',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <main class="mx-auto flex min-h-screen max-w-md flex-col items-center justify-center gap-4 p-6">
      <h1 class="text-2xl font-semibold text-slate-900">Expense Tracker</h1>
      <p class="text-sm text-slate-600">Backend status</p>
      <span
        data-testid="health-status"
        class="rounded-full px-4 py-1 text-sm font-medium"
        [class]="badgeClass()"
      >
        {{ label() }}
      </span>
    </main>
  `,
})
export class HealthStatus implements OnInit {
  private readonly api = inject(ApiService);
  protected readonly state = signal<HealthState>('checking');

  ngOnInit(): void {
    this.api.get<{ status: string }>('health').subscribe({
      next: (res) => this.state.set(res.status === 'ok' ? 'ok' : 'error'),
      error: () => this.state.set('error'),
    });
  }

  protected label(): string {
    switch (this.state()) {
      case 'ok':
        return 'Backend OK';
      case 'error':
        return 'Backend unreachable';
      default:
        return 'Checking…';
    }
  }

  protected badgeClass(): string {
    switch (this.state()) {
      case 'ok':
        return 'bg-emerald-100 text-emerald-800';
      case 'error':
        return 'bg-red-100 text-red-800';
      default:
        return 'bg-slate-100 text-slate-700';
    }
  }
}
