import React, { useMemo, useState } from 'react';
import { BookOpen, Check, RotateCcw } from 'lucide-react';

export const DIMENSION_LABELS = {
  service_mode: 'Servizio',
  delivery_platform: 'Consegne',
  pasta_format: 'Formato',
  extra: 'Aggiunte',
  serving_container: 'Contenitore',
  kitchen_coordination: 'Coordinamento',
  dining_area: 'Sala',
  packaging: 'Confezione',
  preparation_request: 'Preparazione',
  cooking_request: 'Cottura',
  safety_note: 'Allergie',
  other: 'Altro',
};

const meaningKey = meaning => `${meaning.dimension}:${meaning.code}`;
const sameLabel = (left, right) => (
  left.trim().toLocaleUpperCase('it') === right.trim().toLocaleUpperCase('it')
);

const TeachForm = ({ fragment, catalog, saving, onTeach, onCancel }) => {
  const [phrase, setPhrase] = useState(fragment);
  const [label, setLabel] = useState('');
  const [dimension, setDimension] = useState('');
  const existing = catalog.find(item => sameLabel(item.label, label));
  const isNew = Boolean(label.trim()) && !existing;
  const ready = phrase.trim() && label.trim() && (existing || dimension);

  const submit = (event) => {
    event.preventDefault();
    if (!ready || saving) return;
    onTeach({
      phrase: phrase.trim(),
      ...(existing
        ? { meaning_key: meaningKey(existing) }
        : { label: label.trim(), dimension }),
    });
  };

  return (
    <form
      onSubmit={submit}
      className="mt-3 p-3 bg-gray-50 border border-gray-200 rounded-md flex flex-col lg:flex-row lg:items-end gap-3"
    >
      <label className="block lg:w-52">
        <span className="block text-xs font-bold text-gray-600 uppercase mb-1.5">Quando leggi</span>
        <input
          value={phrase}
          maxLength={60}
          onChange={event => setPhrase(event.target.value)}
          className="input-touch w-full"
        />
      </label>
      <label className="block flex-1">
        <span className="block text-xs font-bold text-gray-600 uppercase mb-1.5">Vuol dire</span>
        <input
          value={label}
          maxLength={40}
          list="pasta-annotation-meanings"
          autoComplete="off"
          autoFocus
          onChange={event => setLabel(event.target.value)}
          className="input-touch w-full"
        />
      </label>
      {isNew && (
        <label className="block lg:w-48">
          <span className="block text-xs font-bold text-gray-600 uppercase mb-1.5">Famiglia</span>
          <select
            value={dimension}
            onChange={event => setDimension(event.target.value)}
            className="input-touch w-full"
          >
            <option value="">Scegli</option>
            {Object.entries(DIMENSION_LABELS).map(([value, text]) => (
              <option key={value} value={value}>{text}</option>
            ))}
          </select>
        </label>
      )}
      <div className="flex gap-2">
        <button
          type="submit"
          disabled={!ready || saving}
          className="h-[52px] px-4 inline-flex items-center justify-center gap-2 bg-green-700 hover:bg-green-800 text-white rounded-md text-sm font-bold disabled:opacity-50"
        >
          <Check size={16} aria-hidden="true" />
          Salva
        </button>
        <button
          type="button"
          onClick={onCancel}
          className="h-[52px] px-4 bg-gray-200 hover:bg-gray-300 text-gray-800 rounded-md text-sm font-bold"
        >
          Annulla
        </button>
      </div>
    </form>
  );
};

const PastaAnnotationTeachPanel = ({
  items,
  catalog,
  taught,
  message,
  saving,
  renderExamples,
  onTeach,
  onUndo,
}) => {
  const [openFragment, setOpenFragment] = useState('');
  const sortedCatalog = useMemo(
    () => [...catalog].sort((a, b) => a.label.localeCompare(b.label, 'it')),
    [catalog],
  );

  const teach = async (payload) => {
    if (await onTeach(payload)) setOpenFragment('');
  };

  return (
    <div>
      <datalist id="pasta-annotation-meanings">
        {sortedCatalog.map(item => (
          <option key={meaningKey(item)} value={item.label}>
            {DIMENSION_LABELS[item.dimension] || item.dimension}
          </option>
        ))}
      </datalist>

      {message && (
        <div role="status" className="px-4 py-3 bg-green-50 border-b border-green-200 text-sm font-semibold text-green-900">
          {message}
        </div>
      )}

      {taught.length > 0 && (
        <details className="border-b border-gray-300">
          <summary className="cursor-pointer px-4 py-3 text-sm font-bold text-gray-800">
            Sigle insegnate da te ({taught.length})
          </summary>
          <div className="px-4 pb-3 divide-y divide-gray-200">
            {taught.map(item => (
              <div key={item.id} className="py-2 flex items-center justify-between gap-3">
                <p className="text-sm font-semibold text-gray-800">
                  {item.phrase_normalized} vuol dire {item.label}
                  <span className="font-normal text-gray-500">
                    {' / '}{DIMENSION_LABELS[item.dimension] || item.dimension}
                  </span>
                </p>
                <button
                  type="button"
                  onClick={() => onUndo(item)}
                  disabled={saving}
                  title="Dimentica sigla"
                  aria-label={`Dimentica ${item.phrase_normalized}`}
                  className="w-9 h-9 shrink-0 inline-flex items-center justify-center text-gray-500 hover:text-red-700 hover:bg-red-50 rounded-md disabled:opacity-50"
                >
                  <RotateCcw size={16} aria-hidden="true" />
                </button>
              </div>
            ))}
          </div>
        </details>
      )}

      {items.length === 0 ? (
        <div className="min-h-[220px] flex flex-col items-center justify-center text-center px-6">
          <Check size={30} className="text-green-700" aria-hidden="true" />
          <p className="mt-3 font-bold text-gray-800">Nessun testo da interpretare</p>
        </div>
      ) : (
        <div className="divide-y divide-gray-200">
          {items.map(item => (
            <article key={item.fragment} className="px-4 py-3">
              <div className="flex items-start justify-between gap-4">
                <div className="min-w-0">
                  <p className="font-bold text-gray-950 break-words">
                    {item.fragment}
                    <span className="ml-2 text-sm font-semibold text-gray-600">
                      {Number(item.count || 0).toLocaleString('it-IT')}{' '}
                      {item.count === 1 ? 'volta' : 'volte'}
                    </span>
                  </p>
                  <p className="text-xs text-gray-500 mt-1">{item.locations}</p>
                  <div className="mt-1 overflow-x-auto">{renderExamples(item)}</div>
                </div>
                {openFragment !== item.fragment && (
                  <button
                    type="button"
                    onClick={() => setOpenFragment(item.fragment)}
                    aria-label={`Insegna ${item.fragment}`}
                    className="shrink-0 inline-flex items-center gap-2 bg-gray-900 hover:bg-black text-white px-3 py-2 rounded-md text-sm font-bold"
                  >
                    <BookOpen size={16} aria-hidden="true" />
                    Insegna
                  </button>
                )}
              </div>
              {openFragment === item.fragment && (
                <TeachForm
                  fragment={item.fragment}
                  catalog={sortedCatalog}
                  saving={saving}
                  onTeach={teach}
                  onCancel={() => setOpenFragment('')}
                />
              )}
            </article>
          ))}
        </div>
      )}
    </div>
  );
};

export default PastaAnnotationTeachPanel;
