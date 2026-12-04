import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';

import { HealthStatus } from './health-status';

describe('HealthStatus', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [HealthStatus],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
  });

  async function badgeText(respond: (req: ReturnType<HttpTestingController['expectOne']>) => void) {
    const fixture = TestBed.createComponent(HealthStatus);
    fixture.detectChanges();
    respond(TestBed.inject(HttpTestingController).expectOne('/api/v1/health'));
    await fixture.whenStable();
    fixture.detectChanges();
    return (fixture.nativeElement as HTMLElement)
      .querySelector('[data-testid="health-status"]')
      ?.textContent?.trim();
  }

  it('shows backend OK when the health endpoint responds ok', async () => {
    expect(await badgeText((req) => req.flush({ status: 'ok' }))).toBe('Backend OK');
  });

  it('shows an error when the backend is unreachable', async () => {
    const text = await badgeText((req) =>
      req.flush(null, { status: 500, statusText: 'Server Error' }),
    );
    expect(text).toBe('Backend unreachable');
  });
});
