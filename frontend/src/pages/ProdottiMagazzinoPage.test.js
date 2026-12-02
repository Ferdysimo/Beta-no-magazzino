import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import axios from 'axios';
import ProdottiMagazzinoPage from './ProdottiMagazzinoPage';


jest.mock('axios', () => ({
  __esModule: true,
  default: {
    get: jest.fn(),
    post: jest.fn(),
    put: jest.fn(),
    delete: jest.fn(),
  },
}));

jest.mock('../contexts/AuthContext', () => ({
  useAuth: () => ({ token: 'admin-token', isAdmin: true }),
}));

jest.mock('../components/Header', () => () => <div data-testid="header" />);

global.IS_REACT_ACT_ENVIRONMENT = true;

const setInputValue = (input, value) => {
  const prototype = input.tagName === 'TEXTAREA'
    ? HTMLTextAreaElement.prototype
    : HTMLInputElement.prototype;
  const setter = Object.getOwnPropertyDescriptor(prototype, 'value').set;
  setter.call(input, value);
  input.dispatchEvent(new Event('input', { bubbles: true }));
  input.dispatchEvent(new Event('change', { bubbles: true }));
};

describe('ProdottiMagazzinoPage giustificazione quantità', () => {
  let container;
  let root;

  beforeEach(() => {
    axios.get.mockReset();
    axios.put.mockReset();
    axios.get.mockImplementation((url) => Promise.resolve({
      data: url.includes('/suppliers')
        ? [{ id: 'supplier-1', name: 'Fornitore test' }]
        : [{
            id: 'product-1',
            name: 'Pecorino',
            unit: 'buste',
            supplier: 'Fornitore test',
            quantity: 10,
          }],
    }));
    axios.put.mockResolvedValue({ data: {} });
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

  test('mostra il motivo solo se cambia lo stock e lo invia al backend', async () => {
    await act(async () => {
      root.render(<ProdottiMagazzinoPage />);
    });
    await flush();

    act(() => {
      container.querySelector('[data-testid="edit-product-product-1"]').click();
    });
    expect(container.querySelector('[data-testid="product-quantity-reason"]')).toBeNull();

    act(() => {
      setInputValue(container.querySelector('[data-testid="product-quantity-input"]'), '15');
    });
    expect(container.querySelector('[data-testid="product-quantity-reason"]')).not.toBeNull();

    await act(async () => {
      container.querySelector('form').dispatchEvent(
        new Event('submit', { bubbles: true, cancelable: true }),
      );
    });
    expect(axios.put).not.toHaveBeenCalled();
    expect(container.textContent).toContain('Inserisci una giustificazione');

    act(() => {
      setInputValue(
        container.querySelector('[data-testid="product-quantity-reason"]'),
        'Rettifica inventario fisico',
      );
    });
    await act(async () => {
      container.querySelector('form').dispatchEvent(
        new Event('submit', { bubbles: true, cancelable: true }),
      );
    });
    await flush();

    expect(axios.put).toHaveBeenCalledWith(
      expect.stringContaining('/products/product-1'),
      expect.objectContaining({
        quantity: 15,
        reason: 'Rettifica inventario fisico',
      }),
      { headers: { Authorization: 'Bearer admin-token' } },
    );
  });
});
