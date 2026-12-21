// Calcolatrice del conto cliente in Cassa: somma paste e bevande inviate
// dall'ultimo azzeramento (BLOC MAIUSC o pulsante). Le righe puntano alla
// comanda o alla bevanda registrata, cosi una modifica successiva ricalcola
// il conto.
import { findPasta } from './pastaMatch';

const round2 = (n) => Math.round(n * 100) / 100;

export const pastaCalcItem = (order, description) => ({
  kind: 'pasta',
  orderId: order?.id || '',
  description: String(order?.description ?? description ?? ''),
});

export const beverageCalcItem = (entry) => ({
  kind: 'bevanda',
  entryId: entry?.id || '',
  sigla: entry?.sigla,
  quantity: Number(entry?.quantity || 0),
});

const pastaLine = (description, pastaDict) => {
  const match = findPasta(description, pastaDict);
  return {
    label: match ? match.sigla : String(description || '').trim().toUpperCase(),
    amount: match ? round2(Number(match.price || 0)) : null,
  };
};

const beverageLine = (sigla, quantity, beverages) => {
  const item = (beverages || []).find(b => b.sigla === sigla);
  const qty = Number(quantity || 0);
  return {
    label: `${qty < 0 ? '-' : ''}${Math.abs(qty)} ${sigla}`,
    amount: item ? round2(qty * Number(item.price || 0)) : null,
  };
};

/**
 * Righe del conto con i valori ATTUALI: testo della comanda e bevande come
 * sono ora (dopo eventuali modifiche); le bevande cancellate escono dal conto.
 */
export const resolveCalcItems = (items, { orders = [], entries = [], pastaDict = [], beverages = [] } = {}) => {
  const ordersById = new Map(orders.map(o => [o.id, o]));
  const entriesById = new Map(entries.map(e => [e.id, e]));
  return (items || []).flatMap(item => {
    if (item.kind === 'pasta') {
      const order = ordersById.get(item.orderId);
      return [{ ...item, ...pastaLine(order ? order.description : item.description, pastaDict) }];
    }
    const entry = entriesById.get(item.entryId);
    if (entry && entry.deleted) return [];
    const sigla = entry ? entry.sigla : item.sigla;
    const quantity = entry ? entry.quantity : item.quantity;
    return [{ ...item, ...beverageLine(sigla, quantity, beverages) }];
  });
};

export const calcTotal = (items) => round2((items || [])
  .reduce((sum, item) => sum + (item.amount === null || item.amount === undefined ? 0 : item.amount), 0));
