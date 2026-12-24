import React, { act } from 'react';
import { createRoot } from 'react-dom/client';

import LoginPage from './LoginPage';


const mockNavigate = jest.fn();
const mockLogin = jest.fn();

jest.mock('react-router-dom', () => ({
  useNavigate: () => mockNavigate,
}), { virtual: true });
jest.mock('../contexts/AuthContext', () => ({
  useAuth: () => ({ login: mockLogin }),
}));
jest.mock('../components/Header', () => ({ APP_VERSION: 'test' }));

global.IS_REACT_ACT_ENVIRONMENT = true;

describe('LoginPage', () => {
  let container;
  let root;
  const field = (name) => container.querySelector(`[data-testid="login-${name}"]`);

  // Come fa il browser quando inserisce una password salvata.
  const fill = (input, value) => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, value);
    input.dispatchEvent(new Event('input', { bubbles: true }));
  };

  const submitSavedLogin = () => act(async () => {
    fill(field('username'), 'Locale');
    fill(field('password'), 'segreta');
    field('submit').click();
  });

  beforeEach(() => {
    mockNavigate.mockReset();
    mockLogin.mockReset();
    container = document.createElement('div');
    document.body.appendChild(container);
    root = createRoot(container);
    act(() => root.render(<LoginPage />));
  });

  afterEach(() => {
    act(() => root.unmount());
    container.remove();
  });

  test('i campi sono riconoscibili dai gestori di password', () => {
    expect(field('username').form).toBe(field('password').form);
    expect(field('username').getAttribute('autocomplete')).toBe('username');
    expect(field('password').getAttribute('autocomplete')).toBe('current-password');
    expect(field('password').type).toBe('password');
  });

  test('entra con le credenziali inserite dal browser', async () => {
    mockLogin.mockResolvedValue({});
    await submitSavedLogin();
    expect(mockLogin).toHaveBeenCalledWith('Locale', 'segreta');
    expect(mockNavigate).toHaveBeenCalledWith('/home');
  });

  test('mostra il motivo del rifiuto e resta sulla pagina', async () => {
    mockLogin.mockRejectedValue({ response: { data: { detail: 'Troppi tentativi' } } });
    await submitSavedLogin();
    expect(field('error').textContent).toBe('Troppi tentativi');
    expect(field('submit').disabled).toBe(false);
    expect(mockNavigate).not.toHaveBeenCalled();
  });

  test("l'occhio mostra e nasconde la password senza inviare", () => {
    const eye = container.querySelector('[aria-label="Mostra password"]');
    act(() => eye.click());
    expect(field('password').type).toBe('text');
    act(() => eye.click());
    expect(field('password').type).toBe('password');
    expect(mockLogin).not.toHaveBeenCalled();
  });
});
