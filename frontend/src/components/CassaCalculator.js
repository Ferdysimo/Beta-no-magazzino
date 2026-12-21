import React, { useEffect } from 'react';
import { RotateCcw } from 'lucide-react';
import { calcTotal } from '../utils/cassaCalculator';

const fmtEur = (n) => Number(n || 0).toLocaleString('it-IT', {
  minimumFractionDigits: 2, maximumFractionDigits: 2,
});

/**
 * Conto del cliente corrente, al centro della barra gialla della Cassa.
 * BLOC MAIUSC (o il pulsante) azzera il conto; premuto a conto vuoto richiama
 * il conto precedente.
 */
const CassaCalculator = ({ items, previousItems = [], onReset }) => {
  useEffect(() => {
    const onKeyDown = (event) => {
      if (event.key === 'CapsLock' || event.code === 'CapsLock') onReset();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [onReset]);

  const total = calcTotal(items);
  const missing = items.filter(item => item.amount === null).length;

  return (
    <div
      data-testid="cassa-calculator"
      className="flex items-center gap-2 rounded-lg bg-white/90 border border-gray-900/20 px-3 py-1 shadow-sm min-w-0 max-w-[60vw]"
      title="Conto cliente: BLOC MAIUSC azzera, a conto vuoto richiama il precedente"
    >
      <div className="flex flex-col min-w-0">
        <span className="text-[10px] font-bold uppercase leading-none text-gray-600">
          Conto {items.length > 0 ? `(${items.length})` : ''}
        </span>
        <span
          data-testid="cassa-calculator-items"
          className="text-[11px] leading-tight text-gray-700 truncate max-w-[40vw]"
        >
          {items.length === 0
            ? (previousItems.length > 0
              ? `BLOC MAIUSC: conto precedente € ${fmtEur(calcTotal(previousItems))}`
              : 'BLOC MAIUSC azzera')
            : items.map((item, idx) => (
              <span key={idx} className={item.amount === null ? 'text-red-600 font-semibold' : ''}>
                {idx > 0 ? ' + ' : ''}{item.label}{item.amount === null ? ' ?' : ''}
              </span>
            ))}
        </span>
      </div>
      <span data-testid="cassa-calculator-total" className="text-2xl font-extrabold text-gray-900 whitespace-nowrap">
        € {fmtEur(total)}
      </span>
      {missing > 0 && (
        <span className="text-[10px] font-semibold text-red-600 whitespace-nowrap">{missing} senza prezzo</span>
      )}
      <button
        type="button"
        data-testid="cassa-calculator-reset"
        onClick={onReset}
        className="inline-flex h-7 w-7 items-center justify-center rounded bg-gray-900 text-white"
        aria-label={items.length === 0 && previousItems.length > 0 ? 'Richiama conto precedente' : 'Azzera conto'}
        title="Azzera conto, a conto vuoto richiama il precedente (BLOC MAIUSC)"
      >
        <RotateCcw size={14} />
      </button>
    </div>
  );
};

export default CassaCalculator;
