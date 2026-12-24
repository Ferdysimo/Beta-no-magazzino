// 8100 -> "8.100,00 €". Con `signed` mostra anche il più: "+7,50 €".
export const formatEuro = (value, signed = false) => `${Number(value).toLocaleString('it-IT', {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
  useGrouping: 'always',
  ...(signed ? { signDisplay: 'exceptZero' } : {}),
})} €`;

// Legge "8100", "8.100", "8.100,00" o "8100,50 €"; `null` se non è un importo.
export const parseEuro = (text) => {
  const clean = String(text || '').replace(/[\s€]/g, '');
  if (!/^(\d{1,3}(\.\d{3})+|\d+)([.,]\d{1,2})?$/.test(clean)) return null;
  const thousands = clean.replace(/\.(?=\d{3}(?!\d))/g, '');
  const value = Number(thousands.replace(',', '.'));
  return value > 0 ? value : null;
};
