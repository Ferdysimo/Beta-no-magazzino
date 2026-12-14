import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import axios from 'axios';

import ControlliTrasportiPage from './ControlliTrasportiPage';


const mockNavigate = jest.fn();

jest.mock('react-router-dom', () => ({
  useNavigate: () => mockNavigate,
}), { virtual: true });

jest.mock('axios', () => ({
  __esModule: true,
  default: { get: jest.fn() },
}));

jest.mock('../contexts/AuthContext', () => ({
  useAuth: () => ({
    token: 'warehouse-token',
    restaurant: { username: 'Magazziniere', role: 'magazzino' },
  }),
}));

jest.mock('../components/Header', () => () => <div data-testid="header" />);

global.IS_REACT_ACT_ENVIRONMENT = true;

describe('ControlliTrasportiPage Magazziniere', () => {
  let container;
  let root;

  beforeEach(() => {
    mockNavigate.mockReset();
    axios.get.mockReset();
    axios.get.mockImplementation(url => {
      if (url.includes('/transport-checks/restaurants')) {
        return Promise.resolve({ data: [{ id: 'flaminio-id', location: 'Flaminio' }] });
      }
      return Promise.resolve({ data: [] });
    });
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

  test('usa l elenco locali minimale e torna alla home Magazzino', async () => {
    await act(async () => root.render(<ControlliTrasportiPage />));
    await flush();

    expect(axios.get).toHaveBeenCalledWith(
      expect.stringContaining('/transport-checks/restaurants'),
      { headers: { Authorization: 'Bearer warehouse-token' } },
    );
    expect(axios.get).toHaveBeenCalledWith(
      expect.stringContaining('/admin/transport-checks'),
      expect.objectContaining({
        headers: { Authorization: 'Bearer warehouse-token' },
        params: expect.objectContaining({ restaurant_id: 'flaminio-id' }),
      }),
    );

    const backButton = Array.from(container.querySelectorAll('button'))
      .find(button => button.textContent.includes('Magazzino'));
    expect(backButton).not.toBeNull();
    act(() => backButton.click());
    expect(mockNavigate).toHaveBeenCalledWith('/magazzino');
  });
});
