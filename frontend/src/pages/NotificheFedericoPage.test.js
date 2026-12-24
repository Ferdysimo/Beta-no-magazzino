import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import axios from 'axios';

import NotificheFedericoPage from './NotificheFedericoPage';


const mockNavigate = jest.fn();

jest.mock('react-router-dom', () => ({ useNavigate: () => mockNavigate }), { virtual: true });
jest.mock('axios', () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() } }));
jest.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ token: 'token' }) }));
jest.mock('../components/Header', () => () => <div />);

global.IS_REACT_ACT_ENVIRONMENT = true;

describe('NotificheFedericoPage', () => {
  let container;
  let root;

  beforeEach(() => {
    axios.get.mockReset();
    axios.post.mockReset();
    axios.post.mockResolvedValue({ data: { ok: true } });
    container = document.createElement('div');
    document.body.appendChild(container);
    root = createRoot(container);
  });

  afterEach(() => {
    act(() => root.unmount());
    container.remove();
  });

  const render = () => act(async () => { root.render(<NotificheFedericoPage />); });
  const item = (extra) => ({
    id: 'x', location: 'Centro', date: '2026-12-22', missing: ['report', 'piatti'],
    late: [], late_at: null, earlier_upload: null, unread: false, ...extra,
  });

  test('dice locale, giorno e foto mancante, poi segna come lette', async () => {
    axios.get.mockResolvedValue({ data: { unread: 1, days: 14, items: [
      item({ id: 'a', unread: true, earlier_upload: '2026-12-22T17:13:00+01:00' }),
      item({ id: 'b', location: 'Mare', missing: ['piatti'] }),
      item({ id: 'c', location: 'Parco', missing: ['report'] }),
    ] } });
    await render();
    const rows = [...container.querySelectorAll('[data-testid="notifica"]')].map(node => node.textContent);

    expect(rows[0]).toContain('Centro');
    expect(rows[0]).toContain('22 dicembre');
    expect(rows[0]).toContain('Manca la chiusura: report e piatti');
    expect(rows[0]).toContain('17:13');
    expect(rows[1]).toContain('Manca la foto dei piatti');
    expect(rows[2]).toContain('Manca la foto del report');
    expect(axios.post).toHaveBeenCalledTimes(1);
  });

  test('distingue la chiusura arrivata dopo mezzanotte da quella mai arrivata', async () => {
    axios.get.mockResolvedValue({ data: { unread: 0, days: 14, items: [
      item({ id: 'a', missing: [], late: ['report', 'piatti'], late_at: '2026-12-23T01:24:00+01:00' }),
      item({ id: 'b', missing: ['report'], late: ['piatti'], late_at: '2026-12-23T07:58:00+01:00' }),
    ] } });
    await render();
    const rows = [...container.querySelectorAll('[data-testid="notifica"]')].map(node => node.textContent);

    expect(rows[0]).toContain('Chiusura caricata in ritardo: 23 dicembre alle 01:24');
    expect(rows[0]).not.toContain('Manca');
    expect(rows[1]).toContain('Manca la foto del report');
    expect(rows[1]).toContain('Foto dei piatti caricata in ritardo: 23 dicembre alle 07:58');
  });

  test('senza mancanze non segna nulla', async () => {
    axios.get.mockResolvedValue({ data: { unread: 0, days: 14, items: [] } });
    await render();
    expect(container.textContent).toContain('Tutte le chiusure sono state caricate');
    expect(axios.post).not.toHaveBeenCalled();
  });

  test('un errore non sembra mai un "tutto a posto"', async () => {
    axios.get.mockRejectedValue(new Error('rete'));
    await render();
    expect(container.textContent).toContain('Non riesco a leggere le notifiche');
    expect(container.textContent).not.toContain('Tutte le chiusure');
  });
});
