import React, { useCallback, useEffect, useState } from 'react';
import axios from 'axios';
import { Scale } from 'lucide-react';

import FedericoCheckLayout, { CheckError, CheckMessage } from '../components/FedericoCheckLayout';
import { useAuth } from '../contexts/AuthContext';
import { formatDayItalian } from '../utils/formatDate';
import { formatEuro } from '../utils/formatEuro';


const API = `${process.env.REACT_APP_BACKEND_URL}/api`;

const ControlloArrotondamentiPage = () => {
  const { token } = useAuth();
  const [data, setData] = useState(null);
  const [error, setError] = useState(false);

  const load = useCallback(async () => {
    setError(false);
    try {
      const response = await axios.get(`${API}/federico/rounding-checks`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      setData(response.data);
    } catch (err) {
      setError(true);
    }
  }, [token]);

  useEffect(() => { load(); }, [load]);

  return (
    <FedericoCheckLayout
      icon={Scale}
      title="Controllo arrotondamenti"
      description={data
        ? `Giorni con l'arrotondamento oltre ${data.limit} € in più o in meno, ultimi ${data.days} giorni`
        : 'Arrotondamenti fuori misura nel Report'}
      backTo="/federico/notifiche"
    >
      {error && <CheckError text="Non riesco a leggere gli arrotondamenti." onRetry={load} />}
      {!error && !data && <p className="text-gray-500 py-8 text-center">Caricamento...</p>}
      {!error && data && data.items.length === 0 && (
        <CheckMessage>Nessun arrotondamento fuori misura.</CheckMessage>
      )}
      {!error && data && data.items.length > 0 && (
        <ul className="space-y-3">
          {data.items.map(item => (
            <li key={item.id} data-testid="arrotondamento" className="bg-white border border-gray-200 rounded-lg p-4 flex items-center justify-between gap-4">
              <div className="min-w-0">
                <p className="font-bold text-lg text-gray-900">{item.location}</p>
                <p className="text-sm text-gray-600">{formatDayItalian(item.date, true)}</p>
                {item.comment && <p className="text-sm text-gray-800 mt-1 break-words">{item.comment}</p>}
              </div>
              <span className="font-bold text-xl text-red-700 whitespace-nowrap">{formatEuro(item.value, true)}</span>
            </li>
          ))}
        </ul>
      )}
    </FedericoCheckLayout>
  );
};

export default ControlloArrotondamentiPage;
