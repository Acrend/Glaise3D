import { describe, expect, it } from 'vitest';
import { parseStreamEvent } from './events';

describe('parseStreamEvent', () => {
  it('reads the engines of the workers', () => {
    const engines = { driver: '575.51', driver_supported: true, driver_minimum: 570, engines: [] };
    expect(parseStreamEvent(JSON.stringify({ type: 'engines', engines }))).toEqual({
      type: 'engines',
      engines
    });
  });

  it('ignores what is not an event', () => {
    expect(parseStreamEvent('{"type":"engines"}')).toBeNull();
    expect(parseStreamEvent('not json')).toBeNull();
  });
});
