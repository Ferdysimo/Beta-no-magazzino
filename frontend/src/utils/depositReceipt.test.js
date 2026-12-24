import { agreeOnAmount, parseReceipts } from './depositReceipt';

// Scontrini inventati: ogni lettera è larga 10 e ogni riga dista 40.
const row = (index, text) => {
  const words = [];
  text.replace(/\S+/g, (word, start) => {
    words.push({
      text: word,
      bbox: { x0: start * 10, x1: (start + word.length) * 10, y0: index * 40, y1: index * 40 + 20 },
    });
    return word;
  });
  return words;
};
const page = (...lines) => parseReceipts(lines.map((line, index) => row(index, line)));
const amounts = (...lines) => page(...lines).receipts.map(receipt => receipt.amount);

describe('riga TOTALE IMPORTO (EURO)', () => {
  test.each([
    ['TOTALE IMPORTO (EURO)          1.230,00', 1230],
    ['TOTALE IMPORTO (EURO)            850,00', 850],
    ['TOTALE IMPORTO (EURO)         12.345,00', 12345],
    ['| TOTALE IMPORTO (EURO)        1.230,00 i', 1230],
    // Una lettera sbagliata nella voce, o gli zeri dei centesimi sporchi
    ['TOTALE TMPORTO (EURO)          1.230,00', 1230],
    ['TOTALE nego (EURO)             1.230,00', 1230],
    ["TOTALE IMPORTO {E'RO)          1.230,00", 1230],
    ['TOTALE IMPORTO (EURO)          1.230,09', 1230],
    ['TOTALE IMPORTO (EURO)          1. 230 ,00', 1230],
  ])('%s', (line, expected) => {
    expect(amounts(line)).toEqual([expected]);
  });

  test.each([
    'TOTALE IMPORTO (EURO)',
    'TOTALE IMPORTO (EURO)          1.23',
    'TOTALE IMPORTO (EURO)          no 00',
    // Lo sportello accetta solo banconote
    'TOTALE IMPORTO (EURO)          1.233,00',
  ])('non inventa nulla con "%s"', line => {
    expect(amounts(line)).toEqual([null]);
  });

  test('ignora le altre righe e legge la data', () => {
    const result = page(
      'N.RO SPO 0000   DATA 05/11/2026  ORA 17:30',
      'BANCONOTE DA 50 EURO:              20',
      'TOTALE IMPORTO (EURO)          1.000,00',
      'VERSATO SUL C/C PRESSO BANCA',
    );
    expect(result.date).toBe('2026-11-05');
    expect(result.expected).toBe(1);
    expect(result.receipts.map(receipt => receipt.amount)).toEqual([1000]);
  });

  test('riconosce due scontrini, anche affiancati', () => {
    expect(amounts(
      'TOTALE IMPORTO (EURO)          1.000,00     TOTALE IMPORTO (EURO)             90,00',
    )).toEqual([1000, 90]);
    expect(amounts('TOTALE IMPORTO (EURO) 1.000,00', '', 'TOTALE IMPORTO (EURO) 90,00')).toEqual([1000, 90]);
    // Del primo si vede solo l'intestazione: la foto non è letta per intero
    expect(page('N.RO SPO 1', 'N.RO SPO 2', 'TOTALE IMPORTO (EURO) 90,00').expected).toBe(2);
  });
});

describe('accordo tra le letture', () => {
  test.each([
    [[1000, 1000, 1000], 1000, true],
    [[1000, 1000, null], 1000, true],
    [[null, 1000, null, 1000], 1000, true],
    [[1000, 300, 1000, 1000], 1000, true],
    [[1000, null, null, null], 1000, false],
    [[7290, 7290, 7250, 7250], 7290, false],
    [[7290, 7290, 7250, null], 7290, false],
    [[null, null, null, null], null, false],
  ])('%j', (readings, amount, certain) => {
    expect(agreeOnAmount(readings)).toEqual({ amount, certain });
  });
});
