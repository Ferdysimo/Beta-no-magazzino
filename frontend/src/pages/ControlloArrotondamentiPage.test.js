import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import axios from 'axios';

import ControlloArrotondamentiPage from './ControlloArrotondamentiPage';


jest.mock('react-router-dom', () => ({ useNavigate: () => () => {} }), { virtual: true });
jest.mock('axios', () => ({ __esModule: true, default: { get: jest.fn() } }));
jest.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ token: 'token' }) }));
jest.mock('../components/Header', () => () => <div />);

global.IS_REACT_ACT_ENVIRONMENT = true;

describe('ControlloArrotondamentiPage', () => {
  let container;
  let root;

  beforeEach(() => {
    axios.get.mockReset();
    container = document.createElement('div');
    document.body.appendChild(container);
    root = createRoot(container);
  });

  afterEach(() => {
    act(() => root.unmount());
    container.remove();
  });

  const render = () => act(async () => { root.render(<ControlloArrotondamentiPage />); });

  test('mostra locale, giorno, importo con segno e commento', async () => {
    axios.get.mockResolvedValue({ data: { days: 30, limit: 5, items: [
      { id: '1', location: 'Centro', date: '2026-12-10', value: 7.5, comment: 'resto' },
      { id: '2', location: 'Mare', date: '2026-12-09', value: -12, comment: '' },
    ] } });
    await render();
    const rows = [...container.querySelectorAll('[data-testid="arrotondamento"]')].map(node => node.textContent);
    expect(rows[0]).toContain('Centro');
    expect(rows[0]).toContain('10 dicembre');
    expect(rows[0]).toContain('+7,50 €');
    expect(rows[0]).toContain('resto');
    expect(rows[1]).toContain('-12,00 €');
    expect(container.textContent).toContain('oltre 5 €');
  });

  test('distingue il vuoto da un errore', async () => {
    axios.get.mockResolvedValue({ data: { days: 30, limit: 5, items: [] } });
    await render();
    expect(container.textContent).toContain('Nessun arrotondamento fuori misura');
    act(() => root.unmount());
    root = createRoot(container);
    axios.get.mockRejectedValue(new Error('rete'));
    await render();
    expect(container.textContent).toContain('Non riesco a leggere gli arrotondamenti');
    expect(container.textContent).not.toContain('Nessun arrotondamento');
  });
});
