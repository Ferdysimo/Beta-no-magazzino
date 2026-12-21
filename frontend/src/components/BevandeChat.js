import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import axios from 'axios';
import { Check, Edit2, Trash2, X } from 'lucide-react';

const BACKEND_URL = process.env.REACT_APP_BACKEND_URL;
const API = `${BACKEND_URL}/api`;
const POLL_MS = 10000;

const fmtTime = (iso) => {
  if (!iso) return '';
  try {
    return new Date(iso).toLocaleTimeString('it-IT', {
      hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Rome',
    });
  } catch {
    return '';
  }
};

const fmtEur = (n) => Number(n || 0).toLocaleString('it-IT', {
  minimumFractionDigits: 2, maximumFractionDigits: 2,
});

// Testo della riga come lo scrive il cassiere: "1 C", "3 AL", "-1 C", "-2 F".
export const entryToText = (entry) => {
  const qty = Number(entry?.quantity || 0);
  return `${qty < 0 ? '-' : ''}${Math.abs(qty)} ${entry?.sigla || ''}`;
};

// Le sigle a zero (vendita poi stornata) non compaiono; quelle contate nel
// Report ma mai inviate in chat compaiono con 0, cosi la differenza resta visibile.
export const buildTotalsRows = (totals, order = [], counted = null) => {
  const present = new Set([
    ...Object.keys(totals || {}).filter(sigla => Number(totals[sigla]) !== 0),
    ...Object.keys(counted || {}).filter(sigla => Number(counted[sigla]) !== 0),
  ]);
  const known = order.filter(sigla => present.has(sigla));
  const extra = [...present].filter(sigla => !order.includes(sigla)).sort();
  return [...known, ...extra].map(sigla => ({ sigla, qty: Number((totals || {})[sigla] || 0) }));
};

// Testo del riquadro Report: una riga per invio valido, in ordine di arrivo,
// come il testo delle paste.
export const entriesToReportText = (entries) => (entries || [])
  .filter(entry => !entry.deleted)
  .map(entryToText)
  .join('\n');

export const totalEuro = (totals, prices = {}) => Object.entries(totals || {})
  .reduce((sum, [sigla, qty]) => sum + Number(qty || 0) * Number(prices[sigla] || 0), 0);

const errorText = (error, fallback) => error?.response?.data?.detail || fallback;

/**
 * Bevande inviate dalla chat unica della Cassa (pilota Flaminio). Le bevande
 * si scrivono nello stesso campo delle paste; qui si consultano e si correggono.
 *
 * Props:
 * - token: JWT corrente;
 * - date / restaurantId: giornata e locale espliciti (Report storico), altrimenti
 *   oggi e il locale effettivo;
 * - canWrite: abilita modifica e cancellazione delle righe;
 * - layout: 'cassa' (totali + elenco apribile) o 'report' (riquadro come Paste);
 * - refreshKey: cambia dopo un invio dalla Cassa per ricaricare subito;
 * - countedBySigla: vendite dal conteggio del Report (solo sigle con sera
 *   compilata), per evidenziare le differenze;
 * - siglaOrder / prices: ordine e prezzi del catalogo bevande;
 * - onData: riceve `{ entries, totals, hasEntries }` a ogni lettura.
 */
const BevandeChat = ({
  token,
  date = '',
  restaurantId = '',
  canWrite = true,
  layout = 'cassa',
  refreshKey = 0,
  countedBySigla = null,
  siglaOrder = [],
  prices = {},
  onData,
}) => {
  const isReport = layout === 'report';
  const [entries, setEntries] = useState([]);
  const [totals, setTotals] = useState({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [editingId, setEditingId] = useState(null);
  const [editText, setEditText] = useState('');
  const [showList, setShowList] = useState(false);
  const mountedRef = useRef(true);
  const onDataRef = useRef(onData);
  onDataRef.current = onData;

  useEffect(() => {
    // StrictMode monta due volte: riattivare il flag a ogni montaggio.
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  const query = useMemo(() => {
    const params = new URLSearchParams();
    if (date) params.set('date', date);
    if (restaurantId) params.set('restaurant_id', restaurantId);
    const qs = params.toString();
    return qs ? `?${qs}` : '';
  }, [date, restaurantId]);

  const headers = useMemo(() => ({ Authorization: `Bearer ${token}` }), [token]);

  const applyPayload = useCallback((data) => {
    if (!mountedRef.current) return;
    const nextEntries = Array.isArray(data?.entries) ? data.entries : [];
    const nextTotals = data?.totals || {};
    setEntries(nextEntries);
    setTotals(nextTotals);
    if (onDataRef.current) onDataRef.current({ entries: nextEntries, totals: nextTotals, hasEntries: nextEntries.length > 0 });
  }, []);

  const load = useCallback(async () => {
    if (!token) return;
    try {
      const res = await axios.get(`${API}/beverages/entries${query}`, { headers });
      applyPayload(res.data);
    } catch (err) {
      if (mountedRef.current) setError(errorText(err, 'Impossibile leggere le bevande'));
    }
  }, [token, query, headers, applyPayload]);

  useEffect(() => {
    load();
    if (date) return undefined; // giornata storica: nessun polling
    const interval = setInterval(load, POLL_MS);
    return () => clearInterval(interval);
  }, [load, date, refreshKey]);

  const startEdit = (entry) => {
    setEditingId(entry.id);
    setEditText(entryToText(entry));
    setError('');
  };

  const saveEdit = async () => {
    if (!editingId || busy) return;
    setBusy(true);
    setError('');
    try {
      const res = await axios.patch(`${API}/beverages/entries/${editingId}`, { text: editText.trim() }, { headers });
      applyPayload(res.data);
      setEditingId(null);
    } catch (err) {
      setError(errorText(err, 'Modifica non salvata. Riprova.'));
    } finally {
      setBusy(false);
    }
  };

  const remove = async (entry) => {
    if (busy) return;
    if (!window.confirm(`Cancellare ${entryToText(entry)} delle ${fmtTime(entry.created_at)}?`)) return;
    setBusy(true);
    setError('');
    try {
      const res = await axios.delete(`${API}/beverages/entries/${entry.id}`, { headers });
      applyPayload(res.data);
    } catch (err) {
      setError(errorText(err, 'Riga non cancellata. Riprova.'));
    } finally {
      setBusy(false);
    }
  };

  const totalRows = buildTotalsRows(totals, siglaOrder, countedBySigla);
  const activeEntries = entries.filter(e => !e.deleted);
  const totalQty = Object.values(totals).reduce((sum, qty) => sum + Number(qty || 0), 0);
  const visibleEntries = [...entries].reverse();

  const chips = totalRows.length > 0 && (
    <div data-testid="bevande-chat-totals" className="flex flex-wrap gap-1">
      {totalRows.map(({ sigla, qty }) => {
        const counted = countedBySigla && sigla in countedBySigla ? Number(countedBySigla[sigla]) : null;
        const diff = counted === null ? 0 : qty - counted;
        return (
          <span
            key={sigla}
            data-testid={`bevande-chat-total-${sigla}`}
            title={counted === null ? undefined : `Chat ${qty} · conteggio Report ${counted}`}
            className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[11px] font-bold ${diff !== 0 ? 'border-amber-400 bg-amber-50 text-amber-800' : 'border-gray-200 bg-gray-50 text-gray-800'}`}
          >
            {sigla} {qty}
            {counted !== null && diff !== 0 && (
              <span className="font-semibold">({diff > 0 ? '+' : ''}{diff} vs conteggio)</span>
            )}
          </span>
        );
      })}
    </div>
  );

  const listToggle = entries.length > 0 && (
    <button
      type="button"
      data-testid="bevande-chat-toggle-list"
      onClick={() => setShowList(v => !v)}
      className="ml-auto text-[11px] font-semibold text-gray-600 underline"
    >
      {showList ? 'Nascondi invii' : `${canWrite ? 'Correggi' : 'Vedi'} invii (${activeEntries.length})`}
    </button>
  );

  const list = showList && (
    <div className={`overflow-y-auto rounded border border-gray-200 bg-white ${isReport ? 'max-h-40' : 'max-h-72'}`}>
      {visibleEntries.map(entry => {
        const isEditing = editingId === entry.id;
        const negative = Number(entry.quantity) < 0;
        return (
          <div
            key={entry.id}
            data-testid={`bevande-chat-row-${entry.id}`}
            className={`flex items-center gap-2 border-b border-gray-100 px-2 ${isReport ? 'py-0.5 text-[11px]' : 'py-1 text-sm'} ${entry.deleted ? 'text-gray-400 line-through' : negative ? 'text-red-700' : 'text-gray-900'}`}
          >
            <span className="w-11 shrink-0 font-mono">{fmtTime(entry.created_at)}</span>
            {isEditing ? (
              <input
                data-testid="bevande-chat-edit-input"
                value={editText}
                autoFocus
                onChange={e => setEditText(e.target.value.toUpperCase())}
                onKeyDown={e => {
                  if (e.key === 'Enter') { e.preventDefault(); saveEdit(); }
                  if (e.key === 'Escape') setEditingId(null);
                }}
                className="flex-1 min-w-0 border border-amber-400 rounded px-1 font-mono font-bold uppercase"
              />
            ) : (
              <span className="flex-1 min-w-0 truncate font-semibold">
                <span className="font-mono font-bold">{negative ? '−' : ''}{Math.abs(entry.quantity)} {entry.sigla}</span>
                <span className="ml-1 font-normal text-gray-500">{entry.name}{negative ? ' · storno' : ''}{entry.order_number ? ` · con #${entry.order_number}` : ''}</span>
              </span>
            )}
            {!isReport && <span className="hidden sm:inline shrink-0 text-gray-400">{entry.created_by_label}</span>}
            {canWrite && !entry.deleted && (
              <span className="flex shrink-0 gap-1">
                {isEditing ? (
                  <>
                    <button type="button" data-testid="bevande-chat-edit-save" onClick={saveEdit} disabled={busy}
                      className="inline-flex h-6 w-6 items-center justify-center rounded bg-green-600 text-white" aria-label="Salva modifica">
                      <Check size={13} />
                    </button>
                    <button type="button" onClick={() => setEditingId(null)}
                      className="inline-flex h-6 w-6 items-center justify-center rounded bg-gray-300 text-gray-800" aria-label="Annulla modifica">
                      <X size={13} />
                    </button>
                  </>
                ) : (
                  <>
                    <button type="button" data-testid={`bevande-chat-edit-${entry.id}`} onClick={() => startEdit(entry)} disabled={busy}
                      className="inline-flex h-6 w-6 items-center justify-center rounded bg-amber-500 text-white" aria-label="Modifica riga">
                      <Edit2 size={12} />
                    </button>
                    <button type="button" data-testid={`bevande-chat-delete-${entry.id}`} onClick={() => remove(entry)} disabled={busy}
                      className="inline-flex h-6 w-6 items-center justify-center rounded bg-red-500 text-white" aria-label="Cancella riga">
                      <Trash2 size={12} />
                    </button>
                  </>
                )}
              </span>
            )}
          </div>
        );
      })}
    </div>
  );

  const errorBox = error && (
    <div data-testid="bevande-chat-error" className="rounded bg-red-50 border border-red-200 px-2 py-1 text-xs font-semibold text-red-700">
      {error}
    </div>
  );

  if (isReport) {
    return (
      <div data-testid="bevande-chat" className="flex flex-col gap-1 lg:min-h-0 lg:flex-1">
        <textarea
          data-testid="bevande-report-textarea"
          value={entriesToReportText(entries)}
          readOnly
          spellCheck={false}
          title="Auto-popolato dalle bevande mandate dalla Cassa"
          className="w-full h-32 lg:h-auto lg:flex-1 lg:min-h-[80px] p-2 border border-gray-200 bg-gray-50 rounded text-base lg:text-[13px] leading-snug tracking-wide font-semibold text-gray-800 focus:outline-none resize-none cursor-not-allowed"
        />
        {errorBox}
        <div className="flex flex-wrap items-center gap-1">
          {chips}
          {listToggle}
        </div>
        {list}
        <div className="grid grid-cols-2 gap-1 flex-shrink-0">
          <div data-testid="total-bevande-count" className="bg-gray-900 text-white rounded px-2 py-1 flex flex-col items-center">
            <span className="text-[9px] uppercase opacity-70">Tot bevande</span>
            <span className="text-xl font-semibold leading-none">{totalQty}</span>
          </div>
          <div data-testid="total-bevande-euro" className="bg-[#F5C518] text-gray-900 rounded px-2 py-1 flex flex-col items-center">
            <span className="text-[9px] uppercase opacity-80">Tot €</span>
            <span className="text-xl font-semibold leading-none">€{fmtEur(totalEuro(totals, prices))}</span>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div data-testid="bevande-chat" className="flex flex-col gap-1">
      {errorBox}
      <div className="flex flex-wrap items-center gap-1">
        {chips || <span className="text-xs italic text-gray-400">Nessuna bevanda inviata oggi.</span>}
        {listToggle}
      </div>
      {list}
    </div>
  );
};

export default BevandeChat;
