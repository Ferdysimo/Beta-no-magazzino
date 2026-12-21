import { beveragesToText, detectBeverageText, splitOrderText } from './beverageEntry';

const BEVANDE = ['AL', 'AG', 'C', 'CZ', 'F', 'S', 'B', 'VB', 'VR'];
const PASTE = ['CARB', 'CACIO', 'PESTO', 'TART', 'RAGU', 'POM', 'AMAT'];

describe('detectBeverageText', () => {
  test('riconosce bevande, quantita e storni', () => {
    expect(detectBeverageText('1 C', BEVANDE, PASTE)).toEqual({ sigla: 'C', quantity: 1 });
    expect(detectBeverageText('1c', BEVANDE, PASTE)).toEqual({ sigla: 'C', quantity: 1 });
    expect(detectBeverageText('3 al', BEVANDE, PASTE)).toEqual({ sigla: 'AL', quantity: 3 });
    expect(detectBeverageText('2CZ', BEVANDE, PASTE)).toEqual({ sigla: 'CZ', quantity: 2 });
    expect(detectBeverageText('-C', BEVANDE, PASTE)).toEqual({ sigla: 'C', quantity: -1 });
  });

  test('senza numero davanti, paste e ogni altro testo restano comande per la cucina', () => {
    ['C', 'c', 'AL', 'CARB', '12 CARB', 'CARB TA', 'CARB C', 'C TAVOLO 4', 'XX', '0 C', '100 C', ''].forEach(text => {
      expect(detectBeverageText(text, BEVANDE, PASTE)).toBeNull();
    });
  });

  test('se una sigla e sia pasta sia bevanda prevale la pasta', () => {
    expect(detectBeverageText('1 B', BEVANDE, [...PASTE, 'B'])).toBeNull();
  });
});

describe('splitOrderText', () => {
  const split = text => splitOrderText(text, BEVANDE, PASTE);

  test('separa le bevande con numero dal testo della comanda', () => {
    expect(split('CARB 1C')).toEqual({ orderText: 'CARB', beverages: [{ sigla: 'C', quantity: 1 }] });
    expect(split('carb 1c c')).toEqual({ orderText: 'carb c', beverages: [{ sigla: 'C', quantity: 1 }] });
    expect(split('CARB 2 al tavolo 4')).toEqual({ orderText: 'CARB tavolo 4', beverages: [{ sigla: 'AL', quantity: 2 }] });
    expect(split('1b 2c 3al')).toEqual({
      orderText: '',
      beverages: [{ sigla: 'B', quantity: 1 }, { sigla: 'C', quantity: 2 }, { sigla: 'AL', quantity: 3 }],
    });
    expect(split('-C')).toEqual({ orderText: '', beverages: [{ sigla: 'C', quantity: -1 }] });
  });

  test('senza numero la sigla resta nella comanda', () => {
    ['carb c', 'c', 'amat al', 'CARB C 21', '0C carb', 'tavolo 12'].forEach(text => {
      expect(split(text).beverages).toEqual([]);
    });
  });

  test('beveragesToText ricompone il testo per il backend', () => {
    expect(beveragesToText([{ sigla: 'B', quantity: 1 }, { sigla: 'C', quantity: -2 }])).toBe('1B -2C');
  });
});
