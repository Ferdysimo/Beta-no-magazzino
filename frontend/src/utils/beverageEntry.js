// Riconoscimento delle bevande scritte nella chat unica della Cassa.
// Deve restare allineato a `detect_beverage_text` del backend
// (backend/app/services/beverage_entries.py).
const ENTRY_RE = /^\s*(-)?\s*(\d{1,2})?\s*([A-Za-z]{1,4})\s*$/;

/**
 * Ritorna `{ sigla, quantity }` (quantita con segno: negativa = storno) se il
 * testo e quantita (o meno) + sigla bevanda, altrimenti `null`.
 * Se la sigla esiste anche nel dizionario paste prevale la pasta.
 */
export const detectBeverageText = (text, beverageSiglas = [], pastaSiglas = []) => {
  const match = ENTRY_RE.exec(String(text || ''));
  // Serve la quantita davanti ("1 C"): "C" da sola resta una comanda.
  // Lo storno col meno ("-C") e sempre una bevanda.
  if (!match || !(match[1] || match[2])) return null;
  const sigla = match[3].toUpperCase();
  const pasta = new Set(pastaSiglas.map(s => String(s || '').trim().toUpperCase()));
  if (pasta.has(sigla)) return null;
  const beverages = new Set(beverageSiglas.map(s => String(s || '').trim().toUpperCase()));
  if (!beverages.has(sigla)) return null;
  const qty = match[2] ? parseInt(match[2], 10) : 1;
  if (qty < 1 || qty > 99) return null;
  return { sigla, quantity: match[1] ? -qty : qty };
};

export default detectBeverageText;

const TOKEN_RE = /^(-)?(\d{1,2})([A-Za-z]{1,4})$/;
const QTY_RE = /^(-)?(\d{1,2})$/;
const SIGLA_RE = /^[A-Za-z]{1,4}$/;

/**
 * Separa le bevande da un messaggio della chat unica della Cassa.
 * Allineato a `split_order_text` del backend.
 * - bevanda = quantita + sigla: "1C", "2 AL", "-1C" (storno);
 * - senza numero la sigla resta testo della comanda ("carb c");
 * - un messaggio "-C" da solo e uno storno.
 * Ritorna `{ orderText, beverages: [{ sigla, quantity }] }`.
 */
export const splitOrderText = (text, beverageSiglas = [], pastaSiglas = []) => {
  const bev = new Set(beverageSiglas.map(s => String(s || '').trim().toUpperCase()));
  const pasta = new Set(pastaSiglas.map(s => String(s || '').trim().toUpperCase()));
  const isBev = (s) => bev.has(s.toUpperCase()) && !pasta.has(s.toUpperCase());
  const raw = String(text || '').trim();
  const whole = ENTRY_RE.exec(raw);
  if (whole && whole[1] && !whole[2] && isBev(whole[3])) {
    return { orderText: '', beverages: [{ sigla: whole[3].toUpperCase(), quantity: -1 }] };
  }
  const tokens = raw ? raw.split(/\s+/) : [];
  const kept = [];
  const beverages = [];
  for (let i = 0; i < tokens.length; i += 1) {
    const token = tokens[i];
    const m = TOKEN_RE.exec(token);
    if (m && isBev(m[3]) && Number(m[2]) >= 1) {
      beverages.push({ sigla: m[3].toUpperCase(), quantity: m[1] ? -Number(m[2]) : Number(m[2]) });
      continue;
    }
    const q = QTY_RE.exec(token);
    const next = tokens[i + 1];
    if (q && next && SIGLA_RE.test(next) && isBev(next) && Number(q[2]) >= 1) {
      beverages.push({ sigla: next.toUpperCase(), quantity: q[1] ? -Number(q[2]) : Number(q[2]) });
      i += 1;
      continue;
    }
    kept.push(token);
  }
  return { orderText: kept.join(' '), beverages };
};

export const beveragesToText = (beverages) => (beverages || [])
  .map(b => `${b.quantity < 0 ? '-' : ''}${Math.abs(b.quantity)}${b.sigla}`)
  .join(' ');
