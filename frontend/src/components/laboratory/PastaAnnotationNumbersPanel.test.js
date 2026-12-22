import React from 'react';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import PastaAnnotationNumbersPanel from './PastaAnnotationNumbersPanel';

global.IS_REACT_ACT_ENVIRONMENT = true;

const numbers = {
  totals: { pastas: 40000, take_away: 9000, delivery: 4000, extras: 1600, xl: 900 },
  previous_totals: { pastas: 32000, take_away: 6400, delivery: 3200, extras: 1280, xl: 0 },
  by_restaurant: [
    { restaurant_id: 'a', location: 'Grazie', pastas: 30000, take_away: 9000, delivery: 3000 },
    { restaurant_id: 'b', location: 'Nuovo', pastas: 0, take_away: 0, delivery: 0 },
  ],
  groups: {
    delivery: [{ key: 'd:glovo', label: 'Glovo', count: 1500 }],
    formats: Array.from({ length: 8 }, (_, i) => ({ key: `f${i}`, label: `Formato ${i}`, count: 9 - i })),
    extras: [],
    requests: [{ key: 'r:pepe', label: 'Senza PEPE', count: 3200 }],
  },
  pasta_columns: [{ key: 'r:pepe', label: 'Senza PEPE' }],
  by_pasta: [
    { pasta_sigla: 'CARB', pastas: 2000, take_away: 500, xl: 100, signals: { 'r:pepe': 280 } },
  ],
  recognition: {
    corrected_orders: 12,
    corrected_words: [{ written: 'CAARB', pasta_sigla: 'CARB', count: 12 }],
    unrecognized_orders: 77,
  },
};

let container;
let root;
const render = (value) => {
  act(() => root.render(<PastaAnnotationNumbersPanel numbers={value} />));
  return container.textContent;
};

beforeEach(() => {
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
});

test('shows totals, comparison and readable labels', () => {
  const text = render(numbers);
  expect(text).toContain('40.000+25% sul periodo prima');
  expect(text).toContain('9.00022,5%, era 20%');
  expect(text).toContain('Senza pepe');
  expect(text).toContain('Nuovo0--');
  expect(text).toContain('CARB2.00014%25%5%');
  expect(text).toContain('CAARB = CARB (12)');
  expect(text).not.toContain('Cliente da solo');
  expect(text).not.toContain('NaN');
});

test('does not invent a comparison', () => {
  const text = render({ ...numbers, previous_totals: null });
  expect(text).toContain('Nessun confronto');
  expect(text).toContain('22,5% delle paste');
});

test('long lists open on request', () => {
  expect(render(numbers)).not.toContain('Formato 7');
  const button = [...container.querySelectorAll('button')].find(
    item => item.textContent === 'Mostra tutte (8)',
  );
  act(() => button.click());
  expect(container.textContent).toContain('Formato 7');
});
