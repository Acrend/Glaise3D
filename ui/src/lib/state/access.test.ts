import { describe, expect, it } from 'vitest';
import { access } from './access.svelte';

describe('access', () => {
  it('knows nothing before the control plane has answered, and lets nothing load', () => {
    expect(access.status).toBe('unknown');
    expect(access.inside).toBe(false);
    expect(access.required).toBe(false);
  });

  it('is open when no token is required', () => {
    access.settle({ required: false, granted: true });
    expect(access.status).toBe('open');
    expect(access.inside).toBe(true);
    expect(access.required).toBe(false);
  });

  it('is locked until the token is given, then granted', () => {
    access.settle({ required: true, granted: false });
    expect(access.status).toBe('locked');
    expect(access.inside).toBe(false);
    expect(access.required).toBe(true);

    access.enter();
    expect(access.status).toBe('granted');
    expect(access.inside).toBe(true);
    expect(access.required).toBe(true);
  });

  it('is granted at once for a browser that already holds a session', () => {
    access.settle({ required: true, granted: true });
    expect(access.status).toBe('granted');
  });

  it('locks again when the session is gone', () => {
    access.settle({ required: true, granted: true });
    access.lock();
    expect(access.status).toBe('locked');
    expect(access.inside).toBe(false);
  });
});
