import React, { useCallback, useEffect, useRef, useState } from 'react';
import axios from 'axios';
import { Banknote, Image as ImageIcon } from 'lucide-react';

import FedericoCheckLayout, { CheckError, CheckMessage } from '../components/FedericoCheckLayout';
import PhotoLightbox from '../components/PhotoLightbox';
import { useAuth } from '../contexts/AuthContext';
import { createDepositReader } from '../utils/depositReader';
import { formatDayItalian } from '../utils/formatDate';
import { formatEuro, parseEuro } from '../utils/formatEuro';


const BACKEND_URL = process.env.REACT_APP_BACKEND_URL;
const API = `${BACKEND_URL}/api/federico/deposit-checks`;

const GREEN = 'bg-green-100 text-green-800';
const RED = 'bg-red-100 text-red-800';
const YELLOW = 'bg-yellow-100 text-yellow-900';
const GRAY = 'bg-gray-100 text-gray-700';

const STATUS = {
  ok: { label: 'Uguale', color: GREEN },
  different: { label: 'Diverso', color: RED, problem: true },
  missing_photo: { label: 'Manca la foto', color: RED, problem: true },
  missing_number: { label: 'Manca nel Report', color: RED, problem: true },
  to_check: { label: 'Da guardare', color: YELLOW, problem: true },
  to_read: { label: 'Da leggere', color: GRAY },
  described: { label: 'Foto con descrizione', color: GRAY },
  waiting_photo: { label: 'Foto in arrivo', color: GRAY },
  waiting_number: { label: 'Report in arrivo', color: GRAY },
};

const AmountForm = ({ onSave }) => {
  const [text, setText] = useState('');
  const [failed, setFailed] = useState(false);
  const [saving, setSaving] = useState(false);
  const amount = parseEuro(text);

  const submit = async (event) => {
    event.preventDefault();
    if (amount === null || saving) return;
    setSaving(true);
    setFailed(false);
    try {
      await onSave(amount);
    } catch (err) {
      setFailed(true);
      setSaving(false);
    }
  };

  return (
    <form onSubmit={submit} className="mt-3 flex flex-wrap items-center gap-2">
      <input
        type="text"
        inputMode="decimal"
        value={text}
        onChange={event => setText(event.target.value)}
        placeholder="Importo sulla foto"
        aria-label="Importo scritto sulla foto"
        className="w-44 border border-gray-300 rounded-md px-3 py-2 text-base"
      />
      <button
        type="submit"
        disabled={amount === null || saving}
        className="bg-[#F5C518] disabled:opacity-50 text-gray-950 font-bold px-4 py-2 rounded-md"
      >
        Conferma
      </button>
      {failed && <span className="text-sm text-red-700">Non salvato, riprova.</span>}
    </form>
  );
};

const DepositRow = ({ item, onOpen, onSave }) => {
  const [editing, setEditing] = useState(false);
  const { photo, status } = item;
  const canCorrect = status === 'different' || status === 'missing_number';

  return (
    <li data-testid="versamento" className="bg-white border border-gray-200 rounded-lg p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-bold text-gray-900">{formatDayItalian(item.date, true)}</span>
        <span className={`px-3 py-1 rounded-full text-sm font-bold ${STATUS[status].color}`}>
          {STATUS[status].label}
        </span>
      </div>
      <div className="mt-2 flex flex-wrap items-end gap-x-8 gap-y-2">
        <p>
          <span className="block text-xs text-gray-500">Report</span>
          <span className="font-bold text-lg text-gray-900">
            {item.report_amount === null ? '—' : formatEuro(item.report_amount)}
          </span>
        </p>
        <p>
          <span className="block text-xs text-gray-500">Foto</span>
          <span className="font-bold text-lg text-gray-900">
            {photo && photo.amount !== null ? formatEuro(photo.amount) : '—'}
          </span>
        </p>
        {photo && (
          <button
            type="button"
            onClick={() => onOpen(photo)}
            className="ml-auto inline-flex items-center gap-2 bg-gray-200 hover:bg-gray-300 text-gray-800 px-3 py-2 rounded-md font-semibold text-sm"
          >
            <ImageIcon size={17} aria-hidden="true" />
            Vedi foto
          </button>
        )}
      </div>
      {photo && photo.date !== item.date && (
        <p className="text-sm text-gray-500 mt-1">Foto inviata {formatDayItalian(photo.date, true)}</p>
      )}
      {photo && photo.description && (
        <p className="text-sm text-gray-500 mt-1 break-words">Descrizione: {photo.description}</p>
      )}
      {canCorrect && !editing && (
        <button type="button" onClick={() => setEditing(true)} className="mt-2 text-sm font-semibold text-gray-700 underline">
          Correggi importo della foto
        </button>
      )}
      {(status === 'to_check' || (canCorrect && editing)) && (
        <AmountForm onSave={amount => onSave(photo, amount)} />
      )}
    </li>
  );
};

const ControlloVersamentiPage = () => {
  const { token } = useAuth();
  const [data, setData] = useState(null);
  const [error, setError] = useState(false);
  const [progress, setProgress] = useState(null);
  const [unreadable, setUnreadable] = useState(0);
  const [openPhoto, setOpenPhoto] = useState(null);
  // Ogni cambio di locale ferma le letture avviate per quello precedente.
  const runRef = useRef(0);
  const readerRef = useRef(null);

  const saveReading = useCallback((photoId, body) => axios.put(`${API}/${photoId}`, body, {
    headers: { Authorization: `Bearer ${token}` },
  }), [token]);

  const load = useCallback(async (restaurantId, readPhotos = true) => {
    const refresh = async (run) => {
      const response = await axios.get(API, {
        headers: { Authorization: `Bearer ${token}` },
        params: restaurantId ? { restaurant_id: restaurantId } : {},
      });
      if (run === runRef.current) setData(response.data);
      return response.data.items;
    };

    if (!readPhotos) {
      await refresh(runRef.current);
      return;
    }
    runRef.current += 1;
    const run = runRef.current;
    setError(false);
    setProgress(null);
    setUnreadable(0);
    try {
      const pending = (await refresh(run)).filter(item => item.status === 'to_read');
      for (const [index, { photo }] of pending.entries()) {
        if (run !== runRef.current) return;
        setProgress({ current: index + 1, total: pending.length });
        if (!readerRef.current) readerRef.current = createDepositReader();
        let reading = null;
        try {
          reading = await readerRef.current.read(photo.url);
        } catch (err) {
          if (run === runRef.current) setUnreadable(count => count + 1);
        }
        if (run !== runRef.current) return;
        if (reading) {
          await saveReading(photo.id, { amount: reading.amount, certain: reading.certain });
          await refresh(run);
        }
      }
    } catch (err) {
      if (run === runRef.current) setError(true);
    } finally {
      if (run === runRef.current) setProgress(null);
    }
  }, [token, saveReading]);

  useEffect(() => {
    load();
    return () => {
      runRef.current += 1;
      readerRef.current?.close();
      readerRef.current = null;
    };
  }, [load]);

  const confirmAmount = async (photo, amount) => {
    await saveReading(photo.id, { amount, confirmed: true });
    await load(data.restaurant_id, false);
  };

  const selectRestaurant = (restaurantId) => {
    setData(current => ({ ...current, restaurant_id: restaurantId, items: null }));
    load(restaurantId);
  };

  const items = data?.items;
  const problems = (items || []).filter(item => STATUS[item.status].problem).length;

  return (
    <FedericoCheckLayout
      icon={Banknote}
      title="Controllo versamenti"
      description={`Importo della foto e numero nero del VERS${data ? `, ultimi ${data.days} giorni` : ''}`}
      backTo="/federico/notifiche"
    >
      {data && (
        <div className="flex flex-wrap gap-2 mb-5" role="group" aria-label="Locale">
          {data.restaurants.map(({ id, location }) => (
            <button
              key={id}
              type="button"
              aria-pressed={id === data.restaurant_id}
              onClick={() => id !== data.restaurant_id && selectRestaurant(id)}
              className={`px-4 py-2 rounded-md border font-bold ${id === data.restaurant_id
                ? 'bg-[#F5C518] border-yellow-600 text-gray-950'
                : 'bg-white border-gray-300 text-gray-800 hover:border-yellow-500'}`}
            >
              {location}
            </button>
          ))}
        </div>
      )}
      {error && (
        <CheckError text="Non riesco a controllare i versamenti." onRetry={() => load(data?.restaurant_id)} />
      )}
      {!error && !items && <p className="text-gray-500 py-8 text-center">Caricamento...</p>}
      {items && (
        <p className="text-gray-700 mb-3" aria-live="polite">
          {progress
            ? `Sto leggendo la foto ${progress.current} di ${progress.total}...`
            : `${problems ? `Da controllare: ${problems}` : 'Niente da controllare'}`}
        </p>
      )}
      {unreadable > 0 && !progress && (
        <div className="mb-3">
          <CheckError
            text={unreadable === 1 ? 'Una foto non si è aperta.' : `${unreadable} foto non si sono aperte.`}
            onRetry={() => load(data.restaurant_id)}
          />
        </div>
      )}
      {items && items.length === 0 && <CheckMessage>Nessun versamento.</CheckMessage>}
      {items && items.length > 0 && (
        <ul className="space-y-3">
          {items.map((item, index) => (
            <DepositRow
              key={item.photo?.id || `${item.date}-${item.report_amount}-${index}`}
              item={item}
              onOpen={setOpenPhoto}
              onSave={confirmAmount}
            />
          ))}
        </ul>
      )}
      {openPhoto && (
        <PhotoLightbox
          photos={[openPhoto]}
          index={0}
          onChangeIndex={() => {}}
          onClose={() => setOpenPhoto(null)}
          resolve={url => `${BACKEND_URL}${url}`}
        />
      )}
    </FedericoCheckLayout>
  );
};

export default ControlloVersamentiPage;
