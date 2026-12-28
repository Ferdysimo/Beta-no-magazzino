import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import axios from 'axios';

import { OrderProvider, useOrders } from './OrderContext';


jest.mock('axios', () => ({
  __esModule: true,
  default: { get: jest.fn(), post: jest.fn(), patch: jest.fn(), delete: jest.fn() },
}));

jest.mock('./AuthContext', () => ({
  useAuth: () => ({ token: 'token', restaurant: { id: 'grazie' }, canImpersonate: false }),
}));

global.IS_REACT_ACT_ENVIRONMENT = true;

const START = new Date('2026-12-28T09:03:31Z');

const order = (number, extra = {}) => ({
  id: `o${number}`,
  order_number: number,
  description: 'CARB 15',
  restaurant_id: 'grazie',
  status: 'pending',
  created_at: START.toISOString(),
  timer_started: false,
  timer_start_time: null,
  timer_paused: false,
  timer_elapsed: 0,
  kitchen_completed: false,
  monitor_visible: false,
  hidden_generale: false,
  hidden_generale_timer: 0,
  ...extra,
});

let server;          // comande salvate sul server
let sockets;
let ctx;
let renders;
let listChanges;
let container;
let root;
let answerList;      // permette ai test di ritardare una risposta

const listFromServer = () => server
  .filter(o => o.status === 'pending')
  .sort((a, b) => b.order_number - a.order_number)
  .slice(0, 500)
  .map(o => ({ ...o }));

class FakeSocket {
  static OPEN = 1;

  constructor() {
    this.readyState = 0;
    sockets.push(this);
  }

  send() {}

  close() {
    this.readyState = 3;
    this.onclose?.();
  }

  open() {
    this.readyState = 1;
    this.onopen();
  }

  receive(event) {
    this.onmessage({ data: JSON.stringify(event) });
  }
}

const Probe = () => {
  ctx = useOrders();
  renders += 1;
  const { orders } = ctx;
  React.useEffect(() => { listChanges += 1; }, [orders]);
  return null;
};

const wait = async (ms) => {
  for (let left = ms; left >= 0; left -= 100) {
    await act(async () => {
      if (left > 0) jest.advanceTimersByTime(Math.min(100, left));
      for (let i = 0; i < 10; i += 1) await Promise.resolve();
    });
  }
};

const numbers = () => ctx.orders.map(o => o.order_number).sort((a, b) => a - b);

const openPage = async () => {
  await act(async () => { root.render(<OrderProvider><Probe /></OrderProvider>); });
  await wait(0);
};

const connect = async () => {
  await wait(600);
  await act(async () => { sockets[sockets.length - 1].open(); });
  await wait(0);
};

const createOnServer = async (created) => {
  server.push(created);
  // Come il server vero, il messaggio non contiene hidden_generale_timer
  const { hidden_generale_timer: _omitted, ...item } = created;
  const live = sockets[sockets.length - 1];
  if (live?.readyState === 1) {
    await act(async () => { live.receive({ type: 'order_created', order: item }); });
  }
};

beforeEach(() => {
  jest.useFakeTimers('modern');
  jest.setSystemTime(START);
  jest.spyOn(console, 'log').mockImplementation(() => {});
  server = [];
  sockets = [];
  renders = 0;
  listChanges = 0;
  answerList = null;
  global.WebSocket = FakeSocket;
  axios.get.mockReset().mockImplementation(async () => {
    const data = listFromServer();
    if (answerList) await answerList();
    return { data };
  });
  axios.post.mockReset().mockResolvedValue({ data: { ticket: 't' } });
  axios.delete.mockReset().mockResolvedValue({ data: {} });
  container = document.createElement('div');
  root = createRoot(container);
});

afterEach(async () => {
  await act(async () => { root.unmount(); });
  jest.useRealTimers();
  jest.restoreAllMocks();
});

test('una comanda battuta mentre la pagina si collega compare subito', async () => {
  server = [1, 2, 3, 4, 5, 6].map(n => order(n));
  await openPage();
  expect(numbers()).toEqual([1, 2, 3, 4, 5, 6]);

  await createOnServer(order(7));      // nessun collegamento: nessuno la riceve
  await connect();
  await createOnServer(order(8));
  await wait(400);

  expect(numbers()).toEqual([1, 2, 3, 4, 5, 6, 7, 8]);
});

test('una comanda persa per qualsiasi motivo ricompare entro 15 secondi', async () => {
  server = [order(1)];
  await openPage();
  await connect();

  server.push(order(2));               // il messaggio non arriva mai al tablet
  await wait(15000);

  expect(numbers()).toEqual([1, 2]);
});

test('se non manca nulla il controllo non ridisegna la pagina', async () => {
  server = Array.from({ length: 600 }, (_, i) => order(i + 1, {
    timer_started: true, timer_start_time: '2026-12-28T08:00:00Z',
  }));
  await openPage();
  await connect();
  for (let n = 601; n <= 620; n += 1) await createOnServer(order(n));
  await wait(400);
  expect(ctx.orders).toHaveLength(520);

  const before = ctx.orders;
  const [rendersBefore, changesBefore, calls] = [renders, listChanges, axios.get.mock.calls.length];
  await wait(60000);

  expect(axios.get.mock.calls.length).toBeGreaterThanOrEqual(calls + 4);
  expect(ctx.orders).toBe(before);     // stessa lista: niente paste tolte o riapparse
  expect(listChanges).toBe(changesBefore);
  expect(renders).toBe(rendersBefore);
});

test('le paste cancellate restano cancellate e i timer non ripartono', async () => {
  const old = '2026-12-28T08:00:00Z';
  server = Array.from({ length: 500 }, (_, i) => order(i + 1, { timer_started: true, timer_start_time: old }));
  await openPage();
  await connect();

  await act(async () => {
    for (let n = 1; n <= 300; n += 1) {
      server[n - 1] = { ...server[n - 1], kitchen_completed: true };
      sockets[0].receive({ type: 'order_updated', order: server[n - 1] });
    }
  });
  await createOnServer(order(501));
  await wait(60000);

  const onBoiler = ctx.orders.filter(o => !o.kitchen_completed);
  expect(onBoiler).toHaveLength(201);
  expect(onBoiler.filter(o => o.timer_started).every(o => o.timer_start_time === old)).toBe(true);
  expect(new Set(ctx.orders.map(o => o.id)).size).toBe(ctx.orders.length);
});

test('una risposta lenta non cancella le comande arrivate nel frattempo', async () => {
  server = [order(1), order(2)];
  await openPage();
  await connect();

  let release;
  answerList = () => new Promise(resolve => { release = resolve; });
  await wait(15000);                   // il controllo parte e resta in attesa
  answerList = null;
  await createOnServer(order(3));
  await act(async () => {
    server[0] = { ...server[0], kitchen_completed: true };
    sockets[0].receive({ type: 'order_updated', order: server[0] });
  });
  await wait(400);
  await act(async () => { release(); });
  await wait(0);

  expect(numbers()).toEqual([1, 2, 3]);
  expect(ctx.orders.find(o => o.id === 'o1').kitchen_completed).toBe(true);
});

test('una lettura vecchia arrivata tardi non sostituisce quella nuova', async () => {
  server = [order(1)];
  let release;
  answerList = () => new Promise(resolve => { release = resolve; });
  await openPage();                    // prima lettura ferma sulla rete
  answerList = null;
  server.push(order(2));
  await connect();
  expect(numbers()).toEqual([1, 2]);

  await act(async () => { release(); });
  await wait(0);
  expect(numbers()).toEqual([1, 2]);
});

test('una comanda appena eliminata qui non riappare', async () => {
  server = [order(1), order(2)];
  await openPage();
  await connect();

  let release;
  answerList = () => new Promise(resolve => { release = resolve; });
  await wait(15000);
  answerList = null;
  await act(async () => { await ctx.deleteOrder('o2'); });
  server = server.filter(o => o.id !== 'o2');
  await act(async () => { sockets[0].receive({ type: 'order_deleted', order_id: 'o2' }); });
  await act(async () => { release(); });
  await wait(400);

  expect(numbers()).toEqual([1]);
});

test('con gli aggiornamenti bloccati la lista resta ferma e avvisa solo se serve', async () => {
  server = Array.from({ length: 600 }, (_, i) => order(i + 1));
  await openPage();
  await connect();
  await createOnServer(order(601));
  await wait(400);
  await act(async () => { ctx.setPauseUpdates(true); });
  await wait(30000);
  expect(ctx.newOrdersAvailable).toBe(false);

  server.push(order(602));
  await wait(15000);
  expect(ctx.newOrdersAvailable).toBe(true);
  expect(numbers()).not.toContain(602);

  await act(async () => { ctx.setPauseUpdates(false); });
  await wait(0);
  expect(numbers()).toContain(602);
});

test('a mezzanotte la lista si svuota', async () => {
  server = [order(1), order(2, { status: 'completed' })];
  await openPage();
  await connect();
  server = [];
  await act(async () => { sockets[0].receive({ type: 'daily_reset' }); });
  await wait(16000);
  expect(ctx.orders).toEqual([]);
});
