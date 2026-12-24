import { formatEuro, parseEuro } from './formatEuro';

test('scrive gli importi in italiano', () => {
  expect(formatEuro(8100)).toBe('8.100,00 €');
  expect(formatEuro(7.5, true)).toBe('+7,50 €');
  expect(formatEuro(-12, true)).toBe('-12,00 €');
});

test.each([
  ['8100', 8100], ['8.100', 8100], ['8.100,00', 8100], ['8100,50 €', 8100.5], ['8100.50', 8100.5],
  ['12.345', 12345], ['', null], ['0', null], ['-5', null], ['4,1000', null], ['abc', null], ['1.2.3', null],
])('legge "%s"', (text, expected) => {
  expect(parseEuro(text)).toBe(expected);
});
