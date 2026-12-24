import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import axios from 'axios';

import FedericoHubPage, { FEDERICO_HUBS } from './FedericoHubPage';


const mockNavigate = jest.fn();

jest.mock('react-router-dom', () => ({
  useNavigate: () => mockNavigate,
}), { virtual: true });

jest.mock('../components/Header', () => () => <div data-testid="header" />);
jest.mock('axios', () => ({ __esModule: true, default: { get: jest.fn() } }));
jest.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ token: 'token' }) }));

global.IS_REACT_ACT_ENVIRONMENT = true;

describe('FedericoHubPage', () => {
  let container;
  let root;

  beforeEach(() => {
    mockNavigate.mockReset();
    axios.get.mockReset();
    axios.get.mockResolvedValue({ data: { unread: 0 } });
    container = document.createElement('div');
    document.body.appendChild(container);
    root = createRoot(container);
  });

  afterEach(() => {
    act(() => root.unmount());
    container.remove();
  });

  const renderSection = async (section) => {
    await act(async () => {
      root.render(<FedericoHubPage section={section} />);
      await Promise.resolve();
    });
  };

  test.each(Object.entries(FEDERICO_HUBS))(
    'mostra tutti i collegamenti della sezione %s',
    async (section, hub) => {
      await renderSection(section);
      expect(container.textContent).toContain(hub.title);

      for (const item of hub.items) {
        const button = container.querySelector(`[data-testid="${item.testId}"]`);
        expect(button).not.toBeNull();
        await act(async () => button.dispatchEvent(new MouseEvent('click', { bubbles: true })));
        expect(mockNavigate).toHaveBeenLastCalledWith(item.path);
      }
    },
  );

  test('mostra sul riquadro Notifiche quante sono nuove', async () => {
    axios.get.mockResolvedValue({ data: { unread: 3 } });
    await renderSection('controlli');
    const badge = container.querySelector('[data-testid="hub-federico-notifiche"] [data-testid="notification-badge"]');
    expect(badge.textContent).toBe('3');
  });

  test('i prezzi non leggono le notifiche', async () => {
    await renderSection('prezzi');
    expect(axios.get).not.toHaveBeenCalled();
  });

  test('torna alla Home di Federico', async () => {
    await renderSection('controlli');
    const back = container.querySelector('[data-testid="tools-hub-back"]');
    await act(async () => back.dispatchEvent(new MouseEvent('click', { bubbles: true })));
    expect(mockNavigate).toHaveBeenCalledWith('/home');
  });
});
