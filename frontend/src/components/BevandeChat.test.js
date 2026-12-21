import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import axios from 'axios';
import BevandeChat, {
  buildTotalsRows,
  entriesToReportText,
  entryToText,
  totalEuro,
} from './BevandeChat';

jest.mock('axios', () => ({
  __esModule: true,
  default: {
    get: jest.fn(),
    patch: jest.fn(),
    delete: jest.fn(),
  },
}));

global.IS_REACT_ACT_ENVIRONMENT = true;

const payload = (entries) => ({
  data: {
    entries,
    totals: entries.filter(e => !e.deleted).reduce((acc, e) => {
      acc[e.sigla] = (acc[e.sigla] || 0) + e.quantity;
      return acc;
    }, {}),
  },
});

const ENTRIES = [
  { id: 'e1', sigla: 'C', name: 'Coca-Cola', quantity: 2, created_at: '2026-12-09T11:00:00Z' },
  { id: 'e2', sigla: 'AL', name: 'Acqua naturale', quantity: 3, created_at: '2026-12-09T11:05:00Z' },
  { id: 'e3', sigla: 'C', name: 'Coca-Cola', quantity: -1, created_at: '2026-12-09T11:10:00Z' },
  { id: 'e4', sigla: 'F', name: 'Fanta', quantity: 1, created_at: '2026-12-09T11:12:00Z', deleted: true },
];

describe('helpers', () => {
  test('entryToText ricostruisce il testo scritto in Cassa', () => {
    expect(entryToText({ sigla: 'C', quantity: 1 })).toBe('1 C');
    expect(entryToText({ sigla: 'AL', quantity: 3 })).toBe('3 AL');
    expect(entryToText({ sigla: 'F', quantity: -2 })).toBe('-2 F');
  });

  test('il testo del Report esclude le righe cancellate e segue l ordine di invio', () => {
    expect(entriesToReportText(ENTRIES)).toBe('2 C\n3 AL\n-1 C');
  });

  test('totali: catalogo, sigle contate ma non inviate e importo', () => {
    expect(buildTotalsRows({ F: 1, C: 2, S: 0 }, ['C', 'F'], { AL: 3, B: 0 })).toEqual([
      { sigla: 'C', qty: 2 },
      { sigla: 'F', qty: 1 },
      { sigla: 'AL', qty: 0 },
    ]);
    expect(totalEuro({ C: 1, AL: 3 }, { C: 2, AL: 1 })).toBe(5);
  });
});

describe('BevandeChat', () => {
  let container;
  let root;

  beforeEach(() => {
    jest.useFakeTimers();
    container = document.createElement('div');
    document.body.appendChild(container);
    root = createRoot(container);
    axios.get.mockReset();
  });

  afterEach(() => {
    act(() => root.unmount());
    container.remove();
    jest.useRealTimers();
  });

  test('in Cassa non ha un campo proprio: le bevande arrivano dalla chat unica', async () => {
    axios.get.mockResolvedValue(payload(ENTRIES));
    await act(async () => {
      root.render(<BevandeChat token="t" />);
    });
    expect(container.querySelector('input')).toBeNull();
    expect(container.querySelector('[data-testid="bevande-chat-total-C"]').textContent).toContain('C 1');
    expect(container.querySelector('[data-testid="bevande-chat-total-F"]')).toBeNull();
  });

  test('refreshKey ricarica subito dopo un invio dalla Cassa', async () => {
    axios.get.mockResolvedValue(payload([]));
    await act(async () => {
      root.render(<BevandeChat token="t" refreshKey={0} />);
    });
    await act(async () => {
      root.render(<BevandeChat token="t" refreshKey={1} />);
    });
    expect(axios.get).toHaveBeenCalledTimes(2);
  });

  test('nel Report mostra testo e totali come il riquadro Paste', async () => {
    axios.get.mockResolvedValue(payload(ENTRIES));
    await act(async () => {
      root.render(<BevandeChat token="t" layout="report" prices={{ C: 2, AL: 1 }} />);
    });
    expect(container.querySelector('[data-testid="bevande-report-textarea"]').value).toBe('2 C\n3 AL\n-1 C');
    expect(container.querySelector('[data-testid="total-bevande-count"]').textContent).toContain('4');
    expect(container.querySelector('[data-testid="total-bevande-euro"]').textContent).toContain('5,00');
  });

  test('Report storico in sola lettura: nessun pulsante di modifica', async () => {
    axios.get.mockResolvedValue(payload(ENTRIES));
    await act(async () => {
      root.render(<BevandeChat token="t" layout="report" date="2026-12-08" restaurantId="flaminio" canWrite={false} />);
    });
    expect(axios.get).toHaveBeenCalledWith(
      expect.stringContaining('/beverages/entries?date=2026-12-08&restaurant_id=flaminio'),
      expect.any(Object),
    );
    await act(async () => {
      container.querySelector('[data-testid="bevande-chat-toggle-list"]').click();
    });
    expect(container.querySelector('[data-testid="bevande-chat-row-e1"]')).not.toBeNull();
    expect(container.querySelector('[data-testid="bevande-chat-edit-e1"]')).toBeNull();
    expect(container.querySelector('[data-testid="bevande-chat-delete-e1"]')).toBeNull();
  });

  test('evidenzia la differenza con il conteggio del Report', async () => {
    axios.get.mockResolvedValue(payload(ENTRIES));
    await act(async () => {
      root.render(<BevandeChat token="t" countedBySigla={{ C: 2 }} />);
    });
    expect(container.querySelector('[data-testid="bevande-chat-total-C"]').textContent)
      .toContain('-1 vs conteggio');
  });
});
