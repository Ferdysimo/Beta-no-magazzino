import { beverageCalcItem, calcTotal, pastaCalcItem, resolveCalcItems } from './cassaCalculator';

const PASTE = [{ sigla: 'CARB', price: 8 }, { sigla: 'POM', price: 7 }];
const BEVANDE = [{ sigla: 'C', price: 2.5 }, { sigla: 'AL', price: 1 }, { sigla: 'B', price: 3 }];

const items = [
  pastaCalcItem({ id: 'o1', description: 'CARB TA' }),
  pastaCalcItem({ id: 'o2', description: 'SPECIALE' }),
  beverageCalcItem({ id: 'e1', sigla: 'AL', quantity: 3 }),
  beverageCalcItem({ id: 'e2', sigla: 'C', quantity: 2 }),
  beverageCalcItem({ id: 'e3', sigla: 'C', quantity: -1 }),
];

test('somma paste e bevande, lo storno sottrae, le sconosciute non contano', () => {
  const resolved = resolveCalcItems(items, { pastaDict: PASTE, beverages: BEVANDE });
  expect(resolved.map(i => i.label)).toEqual(['CARB', 'SPECIALE', '3 AL', '2 C', '-1 C']);
  expect(resolved[1].amount).toBeNull();
  expect(calcTotal(resolved)).toBe(13.5);
});

test('il conto segue le correzioni di comande e bevande', () => {
  const resolved = resolveCalcItems(items, {
    pastaDict: PASTE,
    beverages: BEVANDE,
    orders: [{ id: 'o1', description: 'POM' }],
    entries: [
      { id: 'e1', sigla: 'B', quantity: 1 },
      { id: 'e2', sigla: 'C', quantity: 2, deleted: true },
      { id: 'e3', sigla: 'C', quantity: -1, deleted: true },
    ],
  });
  expect(resolved.map(i => i.label)).toEqual(['POM', 'SPECIALE', '1 B']);
  expect(calcTotal(resolved)).toBe(10);
});
