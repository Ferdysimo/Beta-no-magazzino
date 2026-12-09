import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import axios from 'axios';
import AuditCassaPage, { auditDisplayValue, prettyField } from './AuditCassaPage';

const mockNavigate = jest.fn();
const mockUseAuth = jest.fn();

jest.mock('react-router-dom', () => ({
  useNavigate: () => mockNavigate,
}), { virtual: true });

jest.mock('axios', () => ({
  __esModule: true,
  default: {
    get: jest.fn(),
  },
}));

jest.mock('../contexts/AuthContext', () => ({
  useAuth: () => mockUseAuth(),
}));

jest.mock('../components/Header', () => () => <div data-testid="header" />);

global.IS_REACT_ACT_ENVIRONMENT = true;

const flaminio = {
  id: 'flaminio-id',
  username: 'Flaminio',
  location: 'Flaminio',
  role: 'restaurant',
};

const brazza = {
  id: 'brazza-id',
  username: 'Brazza',
  location: 'Largo di Brazzà',
  role: 'restaurant',
};

describe('prettyField', () => {
  test('mostra il valore dei tagli invece delle chiavi tecniche', () => {
    expect(prettyField('cash_banconote.big')).toBe('Banconote · 50 €');
    expect(prettyField('cash_banconote.big100')).toBe('Banconote · 100 €');
    expect(prettyField('cash_banconote.d20')).toBe('Banconote · 20 €');
    expect(prettyField('cash_banconote.c50')).toBe('Banconote · 0,50 €');
  });

  test('lascia leggibili le chiavi sconosciute', () => {
    expect(prettyField('cash_banconote.x1')).toBe('Banconote · x1');
  });
});

describe('auditDisplayValue', () => {
  test('ripulisce gli span completi e troncati del campo VERS', () => {
    expect(auditDisplayValue(
      '2770+<span style="color: rgb(220, 38, 38);">500</span>',
      'vers',
    )).toBe('2770+500');
    expect(auditDisplayValue(
      '2770+<span style="color: rgb(220, 38, 38);">52</span><span s',
      'vers',
    )).toBe('2770+52');
  });

  test('non interpreta come HTML i valori degli altri campi audit', () => {
    expect(auditDisplayValue('nota <urgente>', 'comments.ft')).toBe('nota <urgente>');
  });
});

describe('AuditCassaPage restaurant selection', () => {
  let container;
  let root;
  let selectRestaurant;

  beforeEach(() => {
    mockNavigate.mockReset();
    selectRestaurant = jest.fn();
    mockUseAuth.mockReturnValue({
      token: 'test-token',
      canImpersonate: true,
      effectiveRestaurant: brazza,
      selectRestaurant,
    });
    axios.get.mockReset();
    axios.get.mockImplementation((url) => {
      if (url.includes('/admin/restaurants')) {
        return Promise.resolve({ data: [flaminio, brazza] });
      }
      if (url.includes('/admin/audit-log/groups')) {
        return Promise.resolve({ data: { items: [] } });
      }
      return Promise.reject(new Error(`Unexpected URL: ${url}`));
    });
    container = document.createElement('div');
    document.body.appendChild(container);
    root = createRoot(container);
  });

  afterEach(() => {
    act(() => root.unmount());
    container.remove();
  });

  const renderPage = async () => {
    await act(async () => {
      root.render(<AuditCassaPage />);
    });
    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });
  };

  test('parte da tutti i locali per non nascondere movimenti fuori locale', async () => {
    await renderPage();

    const select = container.querySelector(
      '[data-testid="filter-restaurant"]',
    );
    expect(select.value).toBe('');
    const groupsCall = axios.get.mock.calls.find(([url]) => (
      url.includes('/admin/audit-log/groups')
    ));
    expect(groupsCall[0]).not.toContain('restaurant_id=');
  });

  test('cambiare locale aggiorna anche la selezione condivisa', async () => {
    await renderPage();

    const select = container.querySelector(
      '[data-testid="filter-restaurant"]',
    );
    await act(async () => {
      select.value = flaminio.id;
      select.dispatchEvent(new Event('change', { bubbles: true }));
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(selectRestaurant).toHaveBeenCalledWith(flaminio);
  });
});
