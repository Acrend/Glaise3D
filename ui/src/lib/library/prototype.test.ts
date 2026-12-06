import { expect, it } from 'vitest';
import { importProgress } from './prototype';

it('counts imported creations and keeps one reason per skipped item across batches', () => {
  const prior = { imported: 12, skipped: [{ item: 'bad', reason: 'Unreadable' }], remaining: 5 };
  expect(
    importProgress(prior, {
      imported: ['one', 'two'],
      skipped: [
        { item: 'bad', reason: 'Unreadable' },
        { item: 'empty', reason: 'No picture' }
      ],
      remaining: 0
    })
  ).toEqual({
    imported: 14,
    skipped: [prior.skipped[0], { item: 'empty', reason: 'No picture' }],
    remaining: 0
  });
});
