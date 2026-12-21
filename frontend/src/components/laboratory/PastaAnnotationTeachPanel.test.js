import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import PastaAnnotationTeachPanel from './PastaAnnotationTeachPanel';

global.IS_REACT_ACT_ENVIRONMENT = true;

const catalog = [
  { dimension: 'delivery_platform', code: 'glovo', label: 'Glovo' },
];

const setValue = (element, value) => {
  const prototype = element.tagName === 'SELECT'
    ? window.HTMLSelectElement.prototype
    : window.HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(prototype, 'value').set.call(element, value);
  element.dispatchEvent(new Event(
    element.tagName === 'SELECT' ? 'change' : 'input',
    { bubbles: true },
  ));
};

describe('PastaAnnotationTeachPanel', () => {
  let container;
  let root;
  let onTeach;
  let onUndo;

  beforeEach(() => {
    container = document.createElement('div');
    document.body.appendChild(container);
    root = createRoot(container);
    onTeach = jest.fn().mockResolvedValue(true);
    onUndo = jest.fn();
    act(() => {
      root.render(
        <PastaAnnotationTeachPanel
          items={[{ fragment: 'GLVO', count: 12, locations: 'Flaminio 12' }]}
          catalog={catalog}
          taught={[{ id: 'm1', phrase_normalized: 'SOLA', label: 'Senza bibita', dimension: 'other' }]}
          message=""
          saving={false}
          renderExamples={() => null}
          onTeach={onTeach}
          onUndo={onUndo}
        />,
      );
    });
    act(() => container.querySelector('[aria-label="Insegna GLVO"]').click());
  });

  afterEach(() => {
    act(() => root.unmount());
    container.remove();
  });

  const submit = () => act(async () => {
    container.querySelector('form').dispatchEvent(
      new Event('submit', { bubbles: true, cancelable: true }),
    );
  });

  test('collega la sigla a un significato gia presente', async () => {
    const [, label] = container.querySelectorAll('form input');
    act(() => setValue(label, 'glovo'));
    expect(container.querySelector('form select')).toBeNull();
    await submit();
    expect(onTeach).toHaveBeenCalledWith({
      phrase: 'GLVO',
      meaning_key: 'delivery_platform:glovo',
    });
    expect(container.querySelector('form')).toBeNull();
  });

  test('un significato nuovo richiede la famiglia', async () => {
    const [, label] = container.querySelectorAll('form input');
    act(() => setValue(label, 'Uber Eats'));
    await submit();
    expect(onTeach).not.toHaveBeenCalled();
    act(() => setValue(container.querySelector('form select'), 'delivery_platform'));
    await submit();
    expect(onTeach).toHaveBeenCalledWith({
      phrase: 'GLVO',
      label: 'Uber Eats',
      dimension: 'delivery_platform',
    });
  });

  test('una sigla insegnata si puo dimenticare', () => {
    act(() => container.querySelector('[aria-label="Dimentica SOLA"]').click());
    expect(onUndo).toHaveBeenCalledWith(expect.objectContaining({ id: 'm1' }));
  });
});
