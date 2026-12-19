import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import axios from 'axios';
import NuovaRichiestaPage from './NuovaRichiestaPage';


const mockNavigate = jest.fn();
const mockUseParams = jest.fn();

jest.mock('react-router-dom', () => ({
  useNavigate: () => mockNavigate,
  useParams: () => mockUseParams(),
}), { virtual: true });

jest.mock('axios', () => ({
  __esModule: true,
  default: {
    get: jest.fn(),
    post: jest.fn(),
    patch: jest.fn(),
  },
}));

jest.mock('../contexts/AuthContext', () => ({
  useAuth: () => ({
    token: 'restaurant-token',
    restaurant: { id: 'restaurant-1', location: 'Flaminio', role: 'restaurant' },
    effectiveRestaurant: { id: 'restaurant-1', location: 'Flaminio' },
    canImpersonate: false,
  }),
}));

jest.mock('../components/Header', () => () => <div data-testid="header" />);
jest.mock('../components/ZoomableImage', () => () => <div data-testid="image" />);

global.IS_REACT_ACT_ENVIRONMENT = true;

const products = [
  {
    id: 'cinghiale',
    name: 'Ragù di cinghiale',
    unit: 'barattoli',
    supplier: 'Viander',
    quantity: 0,
    real_quantity: 0,
  },
  {
    id: 'pecorino',
    name: 'Pecorino',
    unit: 'buste',
    supplier: 'Pinna',
    quantity: 2,
    real_quantity: 2,
  },
];

describe('NuovaRichiestaPage disponibilità', () => {
  let container;
  let root;

  beforeEach(() => {
    mockNavigate.mockReset();
    mockUseParams.mockReturnValue({});
    axios.get.mockReset();
    axios.post.mockReset();
    axios.patch.mockReset();
    axios.get.mockResolvedValue({ data: products });
    window.alert = jest.fn();
    container = document.createElement('div');
    document.body.appendChild(container);
    root = createRoot(container);
  });

  afterEach(() => {
    act(() => root.unmount());
    container.remove();
  });

  const flush = async () => {
    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
      await Promise.resolve();
    });
  };

  test('un prodotto a disponibilità zero non può essere selezionato', async () => {
    await act(async () => root.render(<NuovaRichiestaPage />));
    await flush();

    const card = container.querySelector('[data-testid="prod-card-cinghiale"]');
    expect(card.textContent).toContain('Non disponibile');
    expect(container.querySelector('[data-testid="inc-cinghiale"]').disabled).toBe(true);
    expect(container.querySelector('[data-testid="qty-cinghiale"]').disabled).toBe(true);
  });

  test('Gioia resta selezionabile anche con saldo negativo', async () => {
    axios.get.mockResolvedValue({ data: [{
      id: 'cola', name: 'Cola', supplier: 'Gioia', quantity: 0,
      real_quantity: -2, allows_negative_stock: true,
    }] });
    await act(async () => root.render(<NuovaRichiestaPage />));
    await flush();
    const card = container.querySelector('[data-testid="prod-card-cola"]');
    expect(card.textContent).toContain('Disponibili: -2');
    const qty = card.querySelector('[data-testid="qty-cola"]');
    expect(qty.disabled).toBe(false);
    act(() => card.querySelector('[data-testid="inc-cola"]').click());
    expect(qty.textContent).toBe('1');
  });

  test('i pulsanti non superano la disponibilità reale', async () => {
    await act(async () => root.render(<NuovaRichiestaPage />));
    await flush();

    const plus = container.querySelector('[data-testid="inc-pecorino"]');
    act(() => {
      plus.click();
      plus.click();
      plus.click();
    });

    expect(container.querySelector('[data-testid="qty-pecorino"]').textContent).toBe('2');
    expect(plus.disabled).toBe(true);
  });

  test('in modifica conserva la quantità già prenotata dal DDT', async () => {
    mockUseParams.mockReturnValue({ id: 'request-1' });
    axios.get.mockImplementation(url => {
      if (url.includes('/warehouse/products')) {
        return Promise.resolve({ data: [{ ...products[0], quantity: 7 }] });
      }
      return Promise.resolve({
        data: {
          id: 'request-1',
          items: [{
            product_id: 'cinghiale',
            product_name: 'Ragù di cinghiale',
            quantity: 7,
            unit: 'barattoli',
          }],
          extra_note: '',
        },
      });
    });

    await act(async () => root.render(<NuovaRichiestaPage />));
    await flush();

    expect(container.querySelector('[data-testid="qty-cinghiale"]').textContent).toBe('7');
    expect(container.querySelector('[data-testid="qty-cinghiale"]').disabled).toBe(false);
    expect(container.querySelector('[data-testid="inc-cinghiale"]').disabled).toBe(true);
    expect(container.querySelector('[data-testid="prod-card-cinghiale"]').textContent)
      .not.toContain('Non disponibile');
  });
});
