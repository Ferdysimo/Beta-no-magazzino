import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import axios from 'axios';

import ControlloVersamentiPage from './ControlloVersamentiPage';
import { createDepositReader } from '../utils/depositReader';


jest.mock('react-router-dom', () => ({ useNavigate: () => () => {} }), { virtual: true });
jest.mock('axios', () => ({ __esModule: true, default: { get: jest.fn(), put: jest.fn() } }));
jest.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ token: 'token' }) }));
jest.mock('../components/Header', () => () => <div />);
jest.mock('../utils/depositReader', () => ({ createDepositReader: jest.fn() }));

global.IS_REACT_ACT_ENVIRONMENT = true;

describe('ControlloVersamentiPage', () => {
  let container;
  let root;
  let read;
  let close;
  let server;

  const photo = (id, extra) => ({
    id, date: '2026-12-10', url: `/api/uploads/${id}`, amount: null, description: '', ...extra,
  });
  const item = (status, extra) => ({ date: '2026-12-10', status, report_amount: 1000, photo: null, ...extra });

  beforeEach(() => {
    read = jest.fn();
    close = jest.fn();
    createDepositReader.mockReset().mockReturnValue({ read, close });
    server = { a: [], b: [] };
    axios.get.mockReset().mockImplementation(async (url, { params }) => ({ data: {
      days: 30,
      restaurants: [{ id: 'a', location: 'Centro' }, { id: 'b', location: 'Mare' }],
      restaurant_id: params.restaurant_id || 'a',
      items: server[params.restaurant_id || 'a'],
    } }));
    axios.put.mockReset().mockResolvedValue({ data: { ok: true } });
    container = document.createElement('div');
    document.body.appendChild(container);
    root = createRoot(container);
  });

  afterEach(() => {
    act(() => root.unmount());
    container.remove();
  });

  const render = () => act(async () => { root.render(<ControlloVersamentiPage />); });
  const rows = () => [...container.querySelectorAll('[data-testid="versamento"]')].map(node => node.textContent);
  const button = text => [...container.querySelectorAll('button')].find(node => node.textContent.includes(text));
  const click = text => act(async () => { button(text).click(); });

  test('mostra i due importi e lo stato di ogni versamento', async () => {
    server.a = [
      item('ok', { photo: photo('1', { amount: 1000 }) }),
      item('different', { photo: photo('2', { amount: 1250 }) }),
      item('missing_photo'),
      item('described', { photo: photo('3', { description: 'A' }) }),
    ];
    await render();

    expect(rows()[0]).toContain('Uguale');
    expect(rows()[1]).toContain('Diverso');
    expect(rows()[1]).toContain('1.000,00 €');
    expect(rows()[1]).toContain('1.250,00 €');
    expect(rows()[2]).toContain('Manca la foto');
    expect(rows()[3]).toContain('Descrizione: A');
    expect(container.textContent).toContain('Da controllare: 2');
    expect(createDepositReader).not.toHaveBeenCalled();
  });

  test('legge una sola volta le foto nuove e salva il risultato', async () => {
    server.a = [item('to_read', { photo: photo('1') })];
    read.mockResolvedValue({ amount: 1000, certain: true, receipts: 1, date: null });
    axios.put.mockImplementation(async () => {
      server.a = [item('ok', { photo: photo('1', { amount: 1000 }) })];
    });
    await render();

    expect(read).toHaveBeenCalledTimes(1);
    expect(axios.put.mock.calls[0][0]).toContain('/federico/deposit-checks/1');
    expect(axios.put.mock.calls[0][1]).toEqual({ amount: 1000, certain: true });
    expect(rows()[0]).toContain('Uguale');
  });

  test('una foto che non si apre non viene salvata e non blocca le altre', async () => {
    server.a = [item('to_read', { photo: photo('1') }), item('to_read', { photo: photo('2') })];
    read.mockRejectedValueOnce(new Error('rete')).mockResolvedValueOnce({ amount: null, certain: false });
    await render();

    expect(axios.put).toHaveBeenCalledTimes(1);
    expect(axios.put.mock.calls[0][0]).toContain('/deposit-checks/2');
    expect(container.textContent).toContain('Una foto non si è aperta');
  });

  test('cambiando locale mostra solo i suoi versamenti', async () => {
    let finish;
    server.a = [item('to_read', { photo: photo('1') })];
    server.b = [item('missing_photo', { report_amount: 700 })];
    read.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    await render();
    await click('Mare');
    await act(async () => { finish({ amount: 1000, certain: true }); });

    expect(rows()).toHaveLength(1);
    expect(rows()[0]).toContain('700,00 €');
    expect(button('Mare').getAttribute('aria-pressed')).toBe('true');
    expect(axios.put).not.toHaveBeenCalled();
  });

  test('se la lettura è incerta Federico scrive l\'importo', async () => {
    server.a = [item('to_check', { photo: photo('1') })];
    await render();
    const input = container.querySelector('input');
    const setValue = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
    expect(button('Conferma').disabled).toBe(true);
    await act(async () => {
      setValue.call(input, '1.250,00');
      input.dispatchEvent(new Event('input', { bubbles: true }));
    });
    server.a = [item('different', { photo: photo('1', { amount: 1250 }) })];
    await click('Conferma');

    expect(axios.put.mock.calls[0][1]).toEqual({ amount: 1250, confirmed: true });
    expect(rows()[0]).toContain('Diverso');
  });

  test('un errore non sembra mai un "tutto a posto"', async () => {
    axios.get.mockReset().mockRejectedValue(new Error('rete'));
    await render();
    expect(container.textContent).toContain('Non riesco a controllare i versamenti');
    expect(container.textContent).not.toContain('Niente da controllare');
  });
});
