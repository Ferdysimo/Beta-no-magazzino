// Riconoscimento paste condiviso da Report e Cassa.

// Listino paste (prezzi modificabili in un solo punto)
export const DEFAULT_PASTA_PRICES = [
  { sigla: 'CARB',    price: 8 },
  { sigla: 'AMAT',    price: 8 },
  { sigla: 'CACIO',   price: 8 },
  { sigla: 'PESTO',   price: 8 },
  { sigla: 'TART',    price: 8 },
  { sigla: 'RAGU',    price: 8 },
  { sigla: 'POM',     price: 7 },
  { sigla: 'CARZUC',  price: 8 },
];

// Riconoscimento sigla pasta — REGOLA: tra il numero d'ordine e la sigla
// possono esserci SOLO spazi/whitespace. Qualunque altro carattere (lettere,
// trattini, punteggiatura) tra numero e sigla → NON riconosciuta.
// Esempi:
//   "42 CARB - PIET"   → ✓ riconosciuta (subito CARB dopo 42)
//   "42 CARB asporto"  → ✓ riconosciuta
//   "42 PIETRO CARB"   → ✗ NON riconosciuta (PIETRO tra 42 e CARB)
//   "42 - CARB"        → ✗ NON riconosciuta ('-' tra 42 e CARB)
//   "CARB tavolo 5"    → ✓ riconosciuta (nessun numero, sigla a inizio)
// XL: se presente come parola intera nella riga → NON riconosciuta (manuale)
export const findPasta = (line, dict) => {
  if (!line) return null;
  const upper = String(line).toUpperCase();
  if (/\bXL\b/.test(upper)) return null;
  const list = (dict && dict.length) ? dict : DEFAULT_PASTA_PRICES;
  const ordered = [...list].sort((a, b) => b.sigla.length - a.sigla.length);
  for (const p of ordered) {
    // Dopo la sigla non può iniziare un'altra parola: usiamo le categorie
    // Unicode invece di `\b`, che in JavaScript considera lettere accentate
    // come caratteri non alfabetici (e riconoscerebbe erroneamente `CARBà`).
    const escaped = p.sigla.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const re = new RegExp(`^\\s*(?:\\d+\\s+)?${escaped}(?![\\p{L}\\p{M}\\p{N}_])`, 'iu');
    if (re.test(upper)) return p;
  }
  return null;
};

export default findPasta;
