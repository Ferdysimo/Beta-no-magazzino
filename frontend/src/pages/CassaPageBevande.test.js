import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import axios from 'axios';

import CassaPage from './CassaPage';

jest.mock('axios', () => ({
  __esModule: true,
  default: { get: jest.fn(), put: jest.fn(), post: jest.fn() },
}));

let mockAuthState;
const mockCreateOrder = jest.fn();

jest.mock('../contexts/AuthContext', () => ({
  useAuth: () => mockAuthState,
}));

jest.mock('../contexts/OrderContext', () => ({
  useOrders: () => ({
    orders: [],
    createOrder: mockCreateOrder,
    deleteOrder: jest.fn(),
    completeOrder: jest.fn(),
    updateOrder: jest.fn(),
  }),
}));

jest.mock('../components/Header', () => ({ center }) => <div data-testid="header">{center}</div>);

global.IS_REACT_ACT_ENVIRONMENT = true;

const flush = async () => {
  await act(async () => {
    await Promise.resolve();
    await Promise.resolve();
    await Promise.resolve();
  });
};

const typeAndSubmit = async (container, text) => {
  const input = container.querySelector('[data-testid="order-input"]');
  await act(async () => {
    const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
    setter.call(input, text);
    input.dispatchEvent(new Event('input', { bubbles: true }));
  });
  await act(async () => {
    container.querySelector('form').dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
    await Promise.resolve();
    await Promise.resolve();
  });
};

const mockGet = (location) => (url) => {
  if (url.includes('/logs/today')) {
    return Promise.resolve({ data: { deletions: { count: 0, logs: [] }, modifications: { count: 0, logs: [] } } });
  }
  if (url.includes('/orders/next-number')) return Promise.resolve({ data: { next_number: 7 } });
  if (url.includes('/kitchen-routing')) return Promise.resolve({ data: { enabled: false, boiler2_siglas: [] } });
  if (url.includes('/beverages/entries')) return Promise.resolve({ data: { entries: [], totals: {} } });
  if (url.endsWith('/beverages')) {
    return Promise.resolve({ data: ['AL', 'C', 'F', 'B'].map(sigla => ({ sigla, name: sigla, price: 2 })) });
  }
  if (url.includes('/pasta-dictionary')) {
    return Promise.resolve({ data: { siglas: ['CARB', 'CACIO'].map(sigla => ({ sigla, price: 8 })) } });
  }
  return Promise.reject(new Error(`Unexpected URL for ${location}: ${url}`));
};

const mockPostEntries = (_url, body) => Promise.resolve({
  data: {
    entries: [],
    totals: {},
    created: String(body.text).split(' ').map((token, idx) => {
      const m = /^(-?)(\d+)([A-Za-z]+)$/.exec(token);
      return { id: `e${idx}`, sigla: m[3].toUpperCase(), quantity: (m[1] ? -1 : 1) * Number(m[2]) };
    }),
  },
});

describe('CassaPage chat unica paste + bevande', () => {
  let container;
  let root;

  const render = async (location) => {
    mockAuthState = {
      token: 'token',
      restaurant: { id: location.toLowerCase(), location, boiler_count: 1 },
      effectiveRestaurant: null,
      canImpersonate: false,
    };
    axios.get.mockImplementation(mockGet(location));
    await act(async () => {
      root.render(<CassaPage />);
    });
    await flush();
  };

  beforeEach(() => {
    jest.useFakeTimers();
    container = document.createElement('div');
    document.body.appendChild(container);
    root = createRoot(container);
    axios.get.mockReset();
    axios.post.mockReset();
    mockCreateOrder.mockReset();
    mockCreateOrder.mockResolvedValue({ id: 'o7', order_number: 7 });
    axios.post.mockImplementation(mockPostEntries);
  });

  afterEach(() => {
    act(() => root.unmount());
    container.remove();
    jest.useRealTimers();
  });

  test('a Flaminio una bevanda va nel registro bevande e non crea un ordine', async () => {
    await render('Flaminio');
    await typeAndSubmit(container, '3 al');

    expect(mockCreateOrder).not.toHaveBeenCalled();
    expect(axios.post).toHaveBeenCalledWith(
      expect.stringContaining('/beverages/entries'),
      { text: '3AL' },
      expect.any(Object),
    );
    expect(container.querySelector('[data-testid="order-number-input"]').value).toBe('7');
    expect(container.querySelector('[data-testid="order-input"]').value).toBe('');
  });

  test('solo bevande in un messaggio: tutte registrate, nessun ordine', async () => {
    await render('Flaminio');
    await typeAndSubmit(container, '1b 2c 3al');

    expect(mockCreateOrder).not.toHaveBeenCalled();
    expect(axios.post).toHaveBeenCalledWith(
      expect.stringContaining('/beverages/entries'),
      { text: '1B 2C 3AL' },
      expect.any(Object),
    );
  });

  test('pasta e bevande insieme: in cucina va solo la pasta, le bevande sono collegate', async () => {
    await render('Flaminio');
    await typeAndSubmit(container, 'carb 1c c');

    expect(mockCreateOrder).toHaveBeenCalledWith('carb c', 7);
    expect(axios.post).toHaveBeenCalledWith(
      expect.stringContaining('/beverages/entries'),
      { text: '1C', order_id: 'o7' },
      expect.any(Object),
    );
  });

  test('a Flaminio una pasta resta un ordine con la sua numerazione', async () => {
    await render('Flaminio');
    await typeAndSubmit(container, 'CARB TA');

    expect(axios.post).not.toHaveBeenCalled();
    expect(mockCreateOrder).toHaveBeenCalledWith('CARB TA', 7);
  });

  test('a Flaminio una sigla bevanda senza numero resta una comanda', async () => {
    await render('Flaminio');
    await typeAndSubmit(container, 'c');

    expect(axios.post).not.toHaveBeenCalled();
    expect(mockCreateOrder).toHaveBeenCalledWith('c', 7);
  });

  test('negli altri locali tutto resta un ordine', async () => {
    await render('Grazie');
    await typeAndSubmit(container, 'C');

    expect(axios.post).not.toHaveBeenCalled();
    expect(mockCreateOrder).toHaveBeenCalledWith('C', 7);
    expect(container.querySelector('[data-testid="cassa-bevande"]')).toBeNull();
  });

  test('l errore del backend sulla bevanda resta visibile e il testo non si perde', async () => {
    axios.post.mockRejectedValue({ response: { data: { detail: 'Storno non possibile' } } });
    await render('Flaminio');
    await typeAndSubmit(container, '-C');

    expect(container.querySelector('[data-testid="cassa-bevande-error"]').textContent).toBe('Storno non possibile');
    expect(container.querySelector('[data-testid="order-input"]').value).toBe('-C');
    expect(mockCreateOrder).not.toHaveBeenCalled();
  });
});

describe('CassaPage calcolatrice conto', () => {
  let container;
  let root;

  beforeEach(() => {
    jest.useFakeTimers();
    container = document.createElement('div');
    document.body.appendChild(container);
    root = createRoot(container);
    axios.get.mockReset();
    axios.post.mockReset();
    mockCreateOrder.mockReset();
    mockCreateOrder.mockResolvedValue({ id: 'o7', order_number: 7 });
    axios.post.mockImplementation(mockPostEntries);
    mockAuthState = {
      token: 'token',
      restaurant: { id: 'flaminio', location: 'Flaminio', boiler_count: 1 },
      effectiveRestaurant: null,
      canImpersonate: false,
    };
    axios.get.mockImplementation(mockGet('Flaminio'));
  });

  afterEach(() => {
    act(() => root.unmount());
    container.remove();
    jest.useRealTimers();
  });

  test('somma paste e bevande e BLOC MAIUSC azzera', async () => {
    await act(async () => {
      root.render(<CassaPage />);
    });
    await flush();
    await typeAndSubmit(container, 'CARB TA');
    await typeAndSubmit(container, '3 al');
    expect(container.querySelector('[data-testid="cassa-calculator-total"]').textContent).toContain('14,00');

    await act(async () => {
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'CapsLock', code: 'CapsLock' }));
    });
    expect(container.querySelector('[data-testid="cassa-calculator-total"]').textContent).toContain('0,00');
    expect(container.querySelector('[data-testid="cassa-calculator-items"]').textContent).toContain('conto precedente € 14,00');

    // A conto vuoto BLOC MAIUSC richiama il conto precedente.
    await act(async () => {
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'CapsLock', code: 'CapsLock' }));
    });
    expect(container.querySelector('[data-testid="cassa-calculator-total"]').textContent).toContain('14,00');
  });
});
