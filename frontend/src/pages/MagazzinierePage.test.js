import React, { act } from 'react';
import { createRoot } from 'react-dom/client';

import MagazzinierePage from './MagazzinierePage';


const mockNavigate = jest.fn();

jest.mock('react-router-dom', () => ({
  useNavigate: () => mockNavigate,
}), { virtual: true });

jest.mock('../components/Header', () => () => <div data-testid="header" />);

global.IS_REACT_ACT_ENVIRONMENT = true;

describe('MagazzinierePage', () => {
  let container;
  let root;

  beforeEach(() => {
    mockNavigate.mockReset();
    container = document.createElement('div');
    document.body.appendChild(container);
    root = createRoot(container);
  });

  afterEach(() => {
    act(() => root.unmount());
    container.remove();
  });

  test('mostra il Controllo trasporti e apre la pagina condivisa con Admin', () => {
    act(() => root.render(<MagazzinierePage />));

    const button = container.querySelector('[data-testid="mag-btn-controllo-trasporti"]');
    expect(button).not.toBeNull();
    act(() => button.click());
    expect(mockNavigate).toHaveBeenCalledWith('/admin/controlli-trasporti');
  });
});
