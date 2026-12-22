import React, { useState } from 'react';

const number = value => Number(value || 0).toLocaleString('it-IT', { useGrouping: 'always' });

const decimal = value => Number(value).toLocaleString('it-IT', { maximumFractionDigits: 1 });

const percent = (value, total) => (
  total ? `${decimal(Number(value || 0) / total * 100)}%` : '-'
);

// The parser writes ingredients in capitals: "Senza PEPE".
const requestLabel = label => String(label || '').replace(
  /[A-Z]{2,}/g,
  word => word.toLowerCase(),
).replace(/^Piu /, 'Più ');

const growthText = (totals, previous) => {
  if (!previous?.pastas) return 'Nessun confronto';
  const growth = (totals.pastas - previous.pastas) / previous.pastas * 100;
  return `${growth > 0 ? '+' : ''}${decimal(growth)}% sul periodo prima`;
};

const shareText = (key, totals, previous) => {
  const share = percent(totals[key], totals.pastas);
  return previous?.pastas
    ? `${share}, era ${percent(previous[key], previous.pastas)}`
    : `${share} delle paste`;
};

const Card = ({ title, children, className = '' }) => (
  <section className={`bg-white border border-gray-300 rounded-md p-4 min-w-0 ${className}`}>
    <h2 className="font-bold text-gray-950 mb-3">{title}</h2>
    {children}
  </section>
);

const ShowAll = ({ open, total, onToggle }) => (
  <button
    type="button"
    onClick={onToggle}
    className="mt-2 min-h-[44px] text-sm font-semibold text-gray-700 underline"
  >
    {open ? 'Mostra meno' : `Mostra tutte (${total})`}
  </button>
);

const VISIBLE_BARS = 7;
const VISIBLE_PASTAS = 10;

const BarList = ({ title, items, format = label => label }) => {
  const [open, setOpen] = useState(false);
  const highest = items[0]?.count || 1;
  return (
    <Card title={title}>
      {items.length === 0 ? (
        <p className="text-sm text-gray-500">Nessuna nel periodo</p>
      ) : (
        <ul className="space-y-2.5">
          {(open ? items : items.slice(0, VISIBLE_BARS)).map(item => (
            <li
              key={item.key}
              className="grid grid-cols-[minmax(0,7.5rem)_1fr_auto] items-center gap-3 text-sm"
            >
              <span className="text-gray-800 break-words">{format(item.label)}</span>
              <span aria-hidden="true">
                <span
                  className="block h-3.5 rounded-r bg-blue-600"
                  style={{ width: `${Math.max(item.count / highest * 100, 1)}%` }}
                />
              </span>
              <span className="font-bold text-gray-950 text-right tabular-nums">
                {number(item.count)}
              </span>
            </li>
          ))}
        </ul>
      )}
      {items.length > VISIBLE_BARS && (
        <ShowAll open={open} total={items.length} onToggle={() => setOpen(value => !value)} />
      )}
    </Card>
  );
};

const HEAD = 'px-2 py-2.5 font-semibold text-gray-600 text-right';
const CELL = 'px-2 py-2.5 text-right text-gray-800 tabular-nums';

const PastaAnnotationNumbersPanel = ({ numbers, selectedRestaurantId = '' }) => {
  const [allPastas, setAllPastas] = useState(false);
  const {
    totals, previous_totals: previous, groups, recognition,
    by_restaurant: restaurants, by_pasta: pastas, pasta_columns: columns,
  } = numbers;
  const tiles = [
    { label: 'Paste', value: totals.pastas, note: growthText(totals, previous) },
    { label: 'Asporto', value: totals.take_away, note: shareText('take_away', totals, previous) },
    { label: 'Consegne', value: totals.delivery, note: shareText('delivery', totals, previous) },
    { label: 'Con aggiunte', value: totals.extras, note: shareText('extras', totals, previous) },
  ];

  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        {tiles.map(tile => (
          <div key={tile.label} className="bg-white border border-gray-300 rounded-md p-4 min-w-0">
            <p className="text-sm text-gray-600">{tile.label}</p>
            <p className="text-2xl sm:text-3xl font-bold text-gray-950 mt-1">{number(tile.value)}</p>
            <p className="text-sm text-gray-600 mt-1">{tile.note}</p>
          </div>
        ))}
      </div>

      <Card title="Confronto tra locali">
        <table className="w-full text-sm">
          <thead className="border-b border-gray-300">
            <tr>
              <th scope="col" className={`${HEAD} !text-left`}>Locale</th>
              <th scope="col" className={HEAD}>Paste</th>
              <th scope="col" className={HEAD}>Asporto</th>
              <th scope="col" className={HEAD}>Consegne</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-200">
            {restaurants.map(item => (
              <tr
                key={item.restaurant_id}
                className={item.restaurant_id === selectedRestaurantId ? 'bg-yellow-50 font-bold' : ''}
              >
                <th scope="row" className="px-2 py-2.5 text-left font-semibold text-gray-950">
                  {item.location}
                </th>
                <td className={CELL}>{number(item.pastas)}</td>
                <td className={CELL}>{percent(item.take_away, item.pastas)}</td>
                <td className={CELL}>{percent(item.delivery, item.pastas)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <BarList title="Consegne" items={groups.delivery} />
        <BarList title="Formati chiesti" items={groups.formats} />
        <BarList title="Aggiunte" items={groups.extras} />
        <BarList title="Senza, poco e altre richieste" items={groups.requests} format={requestLabel} />
      </div>

      <Card title="Cosa chiedono su ogni pasta">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[560px] text-sm">
            <thead className="border-b border-gray-300">
              <tr>
                <th scope="col" className={`${HEAD} !text-left sticky left-0 bg-white`}>Pasta</th>
                <th scope="col" className={HEAD}>Totale</th>
                {columns.map(column => (
                  <th scope="col" key={column.key} className={HEAD}>{requestLabel(column.label)}</th>
                ))}
                <th scope="col" className={HEAD}>Asporto</th>
                <th scope="col" className={HEAD}>XL</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-200">
              {(allPastas ? pastas : pastas.slice(0, VISIBLE_PASTAS)).map(item => (
                <tr key={item.pasta_sigla}>
                  <th
                    scope="row"
                    className="px-2 py-2.5 text-left font-semibold text-gray-950 sticky left-0 bg-white"
                  >
                    {item.pasta_sigla}
                  </th>
                  <td className={CELL}>{number(item.pastas)}</td>
                  {columns.map(column => (
                    <td key={column.key} className={CELL}>
                      {percent(item.signals[column.key], item.pastas)}
                    </td>
                  ))}
                  <td className={CELL}>{percent(item.take_away, item.pastas)}</td>
                  <td className={CELL}>{percent(item.xl, item.pastas)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {pastas.length > VISIBLE_PASTAS && (
          <ShowAll
            open={allPastas}
            total={pastas.length}
            onToggle={() => setAllPastas(value => !value)}
          />
        )}
      </Card>

      <details className="text-sm text-gray-600 px-1">
        <summary className="cursor-pointer py-2 font-semibold">Come sono contate</summary>
        <ul className="list-disc pl-5 space-y-1.5 pb-2">
          <li>Una pasta con TA e Glovo, Deliveroo o Just Eat conta solo tra le consegne.</li>
          <li>
            Qui ci sono anche le {number(totals.xl)} XL e le {number(recognition.corrected_orders)} scritte
            male. Report e Analisi non le riconoscono, quindi i totali possono essere diversi.
          </li>
          {recognition.corrected_words.length > 0 && (
            <li>
              Corrette: {recognition.corrected_words.slice(0, 8).map(item => (
                `${item.written} = ${item.pasta_sigla} (${number(item.count)})`
              )).join(', ')}
            </li>
          )}
          <li>
            {number(recognition.unrecognized_orders)} righe non sono contate perché non iniziano con una
            pasta del listino.
          </li>
        </ul>
      </details>
    </div>
  );
};

export default PastaAnnotationNumbersPanel;
