import React, { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import axios from 'axios';
import { Banknote, Bell, ChevronRight, Scale } from 'lucide-react';

import FedericoCheckLayout, { CheckError, CheckMessage } from '../components/FedericoCheckLayout';
import { useAuth } from '../contexts/AuthContext';
import { formatDayItalian } from '../utils/formatDate';


const API = `${process.env.REACT_APP_BACKEND_URL}/api`;

const CHECK_PAGES = [
  { title: 'Controllo versamenti', path: '/federico/notifiche/versamenti', icon: Banknote },
  { title: 'Controllo arrotondamenti', path: '/federico/notifiche/arrotondamenti', icon: Scale },
];

const missingText = (missing) => {
  if (missing.length > 1) return 'Manca la chiusura: report e piatti';
  return missing[0] === 'piatti' ? 'Manca la foto dei piatti' : 'Manca la foto del report';
};

const sentAt = (value) => new Date(value).toLocaleTimeString('it-IT', {
  hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Rome',
});

const sentDay = (value) => formatDayItalian(
  new Date(value).toLocaleDateString('sv-SE', { timeZone: 'Europe/Rome' }),
);

const lateText = ({ late, late_at: lateAt }) => {
  let what = 'Chiusura caricata';
  if (late.length === 1) what = late[0] === 'piatti' ? 'Foto dei piatti caricata' : 'Foto del report caricata';
  return `${what} in ritardo: ${sentDay(lateAt)} alle ${sentAt(lateAt)}`;
};

const NotificheFedericoPage = () => {
  const { token } = useAuth();
  const navigate = useNavigate();
  const [data, setData] = useState(null);
  const [error, setError] = useState(false);

  const load = useCallback(async () => {
    setError(false);
    const headers = { Authorization: `Bearer ${token}` };
    try {
      const response = await axios.get(`${API}/federico/notifications`, { headers });
      setData(response.data);
      if (response.data.unread > 0) {
        axios.post(`${API}/federico/notifications/read`, {}, { headers }).catch(() => {});
      }
    } catch (err) {
      setError(true);
    }
  }, [token]);

  useEffect(() => { load(); }, [load]);

  return (
    <FedericoCheckLayout
      icon={Bell}
      title="Notifiche"
      description="Controlli e chiusure non caricate"
      backTo="/federico/controlli"
    >
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 mb-6">
        {CHECK_PAGES.map(({ title, path, icon: Icon }) => (
          <button
            key={path}
            type="button"
            onClick={() => navigate(path)}
            className="flex items-center gap-3 text-left bg-white border border-gray-300 hover:border-yellow-500 rounded-lg p-4 font-bold text-gray-900 focus:outline-none focus:ring-2 focus:ring-yellow-500"
          >
            <Icon size={21} className="text-gray-800 shrink-0" aria-hidden="true" />
            <span className="flex-1">{title}</span>
            <ChevronRight size={19} className="text-gray-400 shrink-0" aria-hidden="true" />
          </button>
        ))}
      </div>

      <h2 className="font-bold text-gray-900 mb-3">
        Chiusure non caricate entro mezzanotte{data ? `, ultimi ${data.days} giorni` : ''}
      </h2>
      {error && <CheckError text="Non riesco a leggere le notifiche." onRetry={load} />}
      {!error && !data && <p className="text-gray-500 py-8 text-center">Caricamento...</p>}
      {!error && data && data.items.length === 0 && (
        <CheckMessage>Tutte le chiusure sono state caricate entro mezzanotte.</CheckMessage>
      )}
      {!error && data && data.items.length > 0 && (
        <ul className="space-y-3">
          {data.items.map(item => (
            <li
              key={item.id}
              data-testid="notifica"
              className={`bg-white border rounded-lg p-4 ${item.unread ? 'border-red-400' : 'border-gray-200'}`}
            >
              <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
                <span className="font-bold text-lg text-gray-900">
                  {item.location}
                  {item.unread && <span className="ml-2 text-xs font-bold text-red-700 uppercase">Nuova</span>}
                </span>
                <span className="text-sm text-gray-600">{formatDayItalian(item.date, true)}</span>
              </div>
              {item.missing.length > 0 && <p className="text-gray-800 mt-1">{missingText(item.missing)}</p>}
              {item.late.length > 0 && <p className="text-gray-800 mt-1">{lateText(item)}</p>}
              {item.earlier_upload && (
                <p className="text-sm text-gray-500 mt-1">
                  È arrivata solo quella delle {sentAt(item.earlier_upload)}.
                </p>
              )}
            </li>
          ))}
        </ul>
      )}
    </FedericoCheckLayout>
  );
};

export default NotificheFedericoPage;
