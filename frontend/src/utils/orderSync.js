// GET /api/orders restituisce al massimo le 500 comande con il numero più alto.
export const ORDERS_RESPONSE_LIMIT = 500;

const COMPARED_FIELDS = [
  'order_number',
  'description',
  'status',
  'hidden_generale',
  'hidden_generale_timer',
  'kitchen_completed',
  'monitor_visible',
  'timer_started',
  'timer_start_time',
  'timer_paused',
  'timer_elapsed',
];

export const applyOrderEvents = (orders, events, isGuarded = () => false) => {
  let next = [...orders];
  for (const { type, order, order_id: orderId } of events) {
    if (type === 'order_created') {
      if (!next.some(o => o.id === order.id)) next = [order, ...next];
    } else if (type === 'order_updated') {
      // Note: do NOT skip on guard. The server's order_updated payload is
      // authoritative and contains the full latest document. Skipping it
      // caused stale state on other tablets when actions overlapped (e.g.
      // Flaminio with 2 bollitori), making old kitchen_completed orders
      // appear to "reappear" until the page was reloaded.
      next = next.map(o => o.id === order.id ? order : o);
    } else if (type === 'order_deleted') {
      if (isGuarded(orderId)) continue;
      next = next.filter(o => o.id !== orderId);
    } else if (type === 'daily_reset') {
      next = [];
    }
  }
  return next;
};

// Allinea la lista locale a quella del server. `events` sono i messaggi arrivati
// mentre la risposta era in viaggio, `guardedIds` le comande appena toccate qui.
// Se non è cambiato niente restituisce lo stesso array, così React non ridisegna
// e la Cassa non richiede di nuovo il numero successivo.
export const reconcileOrders = (local, response, { events = [], guardedIds = new Set() } = {}) => {
  const received = applyOrderEvents(response, events);
  const localById = new Map(local.map(o => [o.id, o]));
  const receivedIds = new Set(received.map(o => o.id));
  const lowestNumber = response.length >= ORDERS_RESPONSE_LIMIT
    ? Math.min(...response.map(o => o.order_number))
    : -Infinity;

  const next = received.flatMap(o => {
    if (!guardedIds.has(o.id)) return [o];
    // Azione appena fatta su questo dispositivo: vale lo stato locale. Se la
    // comanda qui non c'è più, è stata appena eliminata.
    return localById.has(o.id) ? [localById.get(o.id)] : [];
  });
  const notInResponse = local.filter(o => !receivedIds.has(o.id) && (
    guardedIds.has(o.id)
    || o.status !== 'pending'              // il server elenca solo quelle in attesa
    || o.order_number < lowestNumber       // oltre il limite della risposta
  ));
  const merged = [...next, ...notInResponse];

  const unchanged = merged.length === local.length && merged.every(o => {
    const current = localById.get(o.id);
    // I messaggi in tempo reale possono omettere i campi vuoti (false, 0, null)
    return current && COMPARED_FIELDS.every(field => (
      (current[field] || null) === (o[field] || null)
    ));
  });
  return unchanged ? local : merged;
};
