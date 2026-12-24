import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext';
import Header from '../components/Header';
import SystemAlertsBanner from '../components/SystemAlertsBanner';
import NotificationBadge from '../components/NotificationBadge';
import useFedericoNotifications from '../hooks/useFedericoNotifications';
import axios from 'axios';
import { BadgeEuro, ClipboardCheck, Settings2, ShieldCheck, Warehouse } from 'lucide-react';

const BACKEND_URL = process.env.REACT_APP_BACKEND_URL;
const API = `${BACKEND_URL}/api`;

const HomePage = () => {
  const { restaurant, token, isAdmin, isSupervisor, isFederico, canImpersonate, effectiveRestaurant, selectRestaurant, clearSelectedRestaurant } = useAuth();
  const navigate = useNavigate();
  const [restaurants, setRestaurants] = useState([]);
  const isSimone = restaurant?.username === 'Simone';
  const unreadNotifications = useFedericoNotifications(token, isFederico && !effectiveRestaurant);

  // Magazziniere goes straight to magazzino
  useEffect(() => {
    if (restaurant?.role === 'magazzino') {
      navigate('/magazzino', { replace: true });
    }
  }, [restaurant, navigate]);

  // Admin/Supervisor: fetch restaurant list
  useEffect(() => {
    if (canImpersonate && token) {
      axios.get(`${API}/admin/restaurants`, {
        headers: { Authorization: `Bearer ${token}` }
      }).then(res => setRestaurants(res.data)).catch(console.error);
    }
  }, [canImpersonate, token]);

  if (isSimone && !effectiveRestaurant) {
    return (
      <div className="min-h-screen bg-[#F5F5F5]">
        <Header />
        <SystemAlertsBanner />
        <main className="max-w-3xl mx-auto p-6">
          <div className="bg-[#ECECEC] border border-gray-300 rounded-lg p-8">
            <div className="flex items-center gap-4 mb-6">
              <img src="/logo-icon.png" alt="Pastasciutta Roma" className="h-16 object-contain" />
              <div>
                <h1 className="font-heading text-3xl font-bold text-gray-800 uppercase">
                  Simone
                </h1>
                <p className="text-gray-600">Selettore locali</p>
              </div>
            </div>

            <div className="space-y-3 mb-6">
              {restaurants.map(r => (
                <button
                  key={r.id}
                  data-testid={`simone-select-${r.location}`}
                  onClick={() => selectRestaurant(r)}
                  className="w-full text-left px-6 py-4 bg-white hover:bg-yellow-50 border border-gray-300 hover:border-[#F5C518] rounded-lg transition-colors"
                >
                  <span className="font-bold text-lg text-gray-800">{r.location}</span>
                </button>
              ))}
            </div>

            <div className="pt-6 border-t border-gray-300 space-y-3">
              <button
                data-testid="simone-diagnostica"
                onClick={() => navigate('/diagnostica')}
                className="w-full text-left px-6 py-4 bg-white hover:bg-yellow-50 border border-gray-300 hover:border-[#F5C518] rounded-lg transition-colors"
              >
                <span className="font-bold text-lg text-gray-800">Diagnostica live</span>
                <span className="block text-xs text-gray-500 mt-0.5">WebSocket, latenze e errori in tempo reale</span>
              </button>
              <button
                data-testid="simone-fatture-globale"
                onClick={() => navigate('/admin/fatture-globale')}
                className="w-full text-left px-6 py-4 bg-white hover:bg-yellow-50 border border-gray-300 hover:border-[#F5C518] rounded-lg transition-colors"
              >
                <span className="font-bold text-lg text-gray-800">Fatture Globali</span>
                <span className="block text-xs text-gray-500 mt-0.5">Carica fatture globali e abbinale ai DDT dei locali</span>
              </button>
              <button
                data-testid="simone-hub-magazzino"
                onClick={() => navigate('/simone/controlli-magazzino')}
                className="w-full flex items-center gap-3 text-left px-6 py-4 bg-white hover:bg-yellow-50 border border-gray-300 hover:border-[#F5C518] rounded-lg transition-colors"
              >
                <Warehouse size={22} className="text-gray-700 shrink-0" aria-hidden="true" />
                <span>
                  <span className="block font-bold text-lg text-gray-800">Controlli magazzino</span>
                  <span className="block text-xs text-gray-500 mt-0.5">Giacenze delle 06:00, richieste merce e trasporti</span>
                </span>
              </button>
              <button
                data-testid="simone-hub-audit"
                onClick={() => navigate('/simone/audit-sistema')}
                className="w-full flex items-center gap-3 text-left px-6 py-4 bg-white hover:bg-yellow-50 border border-gray-300 hover:border-[#F5C518] rounded-lg transition-colors"
              >
                <ShieldCheck size={22} className="text-gray-700 shrink-0" aria-hidden="true" />
                <span>
                  <span className="block font-bold text-lg text-gray-800">Audit sistema</span>
                  <span className="block text-xs text-gray-500 mt-0.5">Caricamenti delle chiusure e ordini nascosti</span>
                </span>
              </button>
              <button
                data-testid="simone-hub-impostazioni"
                onClick={() => navigate('/simone/impostazioni')}
                className="w-full flex items-center gap-3 text-left px-6 py-4 bg-white hover:bg-yellow-50 border border-gray-300 hover:border-[#F5C518] rounded-lg transition-colors"
              >
                <Settings2 size={22} className="text-gray-700 shrink-0" aria-hidden="true" />
                <span>
                  <span className="block font-bold text-lg text-gray-800">Impostazioni amministrative</span>
                  <span className="block text-xs text-gray-500 mt-0.5">Nuovi locali e Laboratorio</span>
                </span>
              </button>
            </div>
          </div>
        </main>
      </div>
    );
  }

  // Admin/Supervisor without selected restaurant: show selector
  if (canImpersonate && !effectiveRestaurant) {
    return (
      <div className="min-h-screen bg-[#F5F5F5]">
        <Header />
        {isAdmin && <SystemAlertsBanner />}
        <main className="max-w-3xl mx-auto p-6">
          <div className="bg-[#ECECEC] border border-gray-300 rounded-lg p-8">
            <div className="flex items-center gap-4 mb-6">
              <img src="/logo-icon.png" alt="Pastasciutta Roma" className="h-16 object-contain" />
              <div>
                <h1 className="font-heading text-3xl font-bold text-gray-800 uppercase">
                  {isFederico ? 'Federico' : isSupervisor ? 'Supervisione' : 'Amministratore'}
                </h1>
                <p className="text-gray-600">Seleziona un locale</p>
              </div>
            </div>
            <div className="space-y-3">
              {restaurants.map(r => (
                <button
                  key={r.id}
                  data-testid={`admin-select-${r.location}`}
                  onClick={() => selectRestaurant(r)}
                  className="w-full text-left px-6 py-4 bg-white hover:bg-yellow-50 border border-gray-300 hover:border-[#F5C518] rounded-lg transition-colors"
                >
                  <span className="font-bold text-lg text-gray-800">{r.location}</span>
                </button>
              ))}
            </div>
            <div className="mt-6 pt-6 border-t border-gray-300 space-y-3">
              <button
                data-testid="admin-numeri"
                onClick={() => navigate('/media-locali')}
                className="w-full text-left px-6 py-4 bg-white hover:bg-yellow-50 border border-gray-300 hover:border-[#F5C518] rounded-lg transition-colors"
              >
                <span className="font-bold text-lg text-gray-800">Numeri</span>
              </button>
              {restaurant?.role === 'admin' && (
              <button
                data-testid="admin-controlli-trasporti"
                onClick={() => navigate('/admin/controlli-trasporti')}
                className="w-full flex items-center gap-3 text-left px-6 py-4 bg-white hover:bg-yellow-50 border border-gray-300 hover:border-[#F5C518] rounded-lg transition-colors"
              >
                <ClipboardCheck size={22} className="text-gray-700 shrink-0" aria-hidden="true" />
                <span>
                  <span className="block font-bold text-lg text-gray-800">Controlli trasporti</span>
                  <span className="block text-xs text-gray-500 mt-0.5">Ricezioni controllate dai locali</span>
                </span>
              </button>
              )}
              {restaurant?.role === 'admin' && (
              <button
                data-testid="admin-analisi-mensile"
                onClick={() => navigate('/analisi-mensile')}
                className="w-full text-left px-6 py-4 bg-white hover:bg-yellow-50 border border-gray-300 hover:border-[#F5C518] rounded-lg transition-colors"
              >
                <span className="font-bold text-lg text-gray-800">Analisi mensile</span>
                <span className="block text-xs text-gray-500 mt-0.5">Scarica il file Excel completo</span>
              </button>
              )}
              {!isFederico && (
              <button
                data-testid="admin-magazzino"
                onClick={() => navigate('/magazzino')}
                className="w-full text-left px-6 py-4 bg-white hover:bg-yellow-50 border border-gray-300 hover:border-[#F5C518] rounded-lg transition-colors"
              >
                <span className="font-bold text-lg text-gray-800">Magazzino</span>
                <span className="block text-xs text-gray-500 mt-0.5">Accedi alle funzionalità del magazziniere</span>
              </button>
              )}
              {!isFederico && (
              <button
                data-testid="admin-cronologia"
                onClick={() => navigate('/magazzino/cronologia')}
                className="w-full text-left px-6 py-4 bg-white hover:bg-yellow-50 border border-gray-300 hover:border-[#F5C518] rounded-lg transition-colors"
              >
                <span className="font-bold text-lg text-gray-800">Cronologia movimenti</span>
                <span className="block text-xs text-gray-500 mt-0.5">Storico carichi, evasioni e forzature di magazzino</span>
              </button>
              )}
              {isFederico && (
              <button
                data-testid="federico-report-spicci-globale"
                onClick={() => navigate('/federico/report-spicci-globale')}
                className="w-full text-left px-6 py-4 bg-white hover:bg-blue-50 border border-gray-300 hover:border-blue-500 rounded-lg transition-colors"
              >
                <span className="font-bold text-lg text-gray-800">Report spicci globale</span>
                <span className="block text-xs text-gray-500 mt-0.5">Modifica i rotolini nel cassetto di tutti i locali da un’unica pagina</span>
              </button>
              )}
              {isFederico && (
              <button
                data-testid="federico-hub-controlli"
                onClick={() => navigate('/federico/controlli')}
                className="w-full flex items-center gap-3 text-left px-6 py-4 bg-white hover:bg-yellow-50 border border-gray-300 hover:border-[#F5C518] rounded-lg transition-colors"
              >
                <ShieldCheck size={22} className="text-gray-700 shrink-0" aria-hidden="true" />
                <span>
                  <span className="flex items-center gap-2 font-bold text-lg text-gray-800">
                    Controlli
                    <NotificationBadge count={unreadNotifications} />
                  </span>
                  <span className="block text-xs text-gray-500 mt-0.5">Notifiche, caricamenti, movimenti e storico chiusure</span>
                </span>
              </button>
              )}
              {isFederico && (
              <button
                data-testid="federico-hub-prezzi"
                onClick={() => navigate('/federico/impostazioni-prezzi')}
                className="w-full flex items-center gap-3 text-left px-6 py-4 bg-white hover:bg-yellow-50 border border-gray-300 hover:border-[#F5C518] rounded-lg transition-colors"
              >
                <BadgeEuro size={22} className="text-gray-700 shrink-0" aria-hidden="true" />
                <span>
                  <span className="block font-bold text-lg text-gray-800">Impostazioni prezzi</span>
                  <span className="block text-xs text-gray-500 mt-0.5">Listini di paste e bevande</span>
                </span>
              </button>
              )}
            </div>
          </div>
        </main>
      </div>
    );
  }

  const showLocation = effectiveRestaurant?.location || restaurant?.location;
  const activeBoilerCount = Number(effectiveRestaurant?.boiler_count ?? restaurant?.boiler_count ?? (showLocation === 'Flaminio' ? 2 : 1));
  const hasSecondBoiler = activeBoilerCount >= 2;
  const monitorCustomersEnabled = effectiveRestaurant?.monitor_customers_enabled
    ?? restaurant?.monitor_customers_enabled
    ?? showLocation === 'Flaminio';

  return (
    <div className="min-h-screen bg-[#F5F5F5]">
      <Header />
      <SystemAlertsBanner />
      
      <main className="max-w-5xl mx-auto p-6">
        <div className="bg-[#ECECEC] border border-gray-300 rounded-lg p-8">
          {/* Logo */}
          <div className="flex items-start mb-8">
            <div>
              <div className="flex items-center gap-4 mb-2">
                <img src="/logo-icon.png" alt="Pastasciutta Roma" className="h-16 object-contain" />
              </div>
              <h1 className="font-heading text-4xl font-bold tracking-tight text-gray-800 uppercase">
                — Pastasciutta —
              </h1>
              <p className="font-heading text-lg tracking-[0.3em] text-gray-600 uppercase">
                Roma
              </p>
              <div className="flex items-center gap-3 mt-4">
                <p className="font-heading text-xl font-semibold text-gray-800" data-testid="restaurant-location">
                  {showLocation}
                </p>
                {canImpersonate && (
                  <button
                    data-testid="admin-switch-location"
                    onClick={clearSelectedRestaurant}
                    className="text-sm bg-gray-200 hover:bg-gray-300 text-gray-700 px-3 py-1 rounded transition-colors"
                  >
                    Cambia locale
                  </button>
                )}
              </div>
            </div>
          </div>

          {/* Main Navigation Buttons */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6 mb-8">
            <div className="space-y-4">
              <button data-testid="btn-cassa" onClick={() => navigate('/cassa')} className="action-button w-auto px-8">
                Cassa
              </button>
              
              <div className="flex flex-wrap gap-2">
                <button data-testid="btn-report-cassa" onClick={() => navigate('/report')}
                  className="bg-[#3B82F6] hover:bg-[#2563EB] text-white px-4 py-2 rounded-md font-medium text-sm transition-colors">
                  Report di cassa
                </button>
                <button data-testid="btn-report-excel" onClick={() => navigate('/report-excel')}
                  className="bg-[#3B82F6] hover:bg-[#2563EB] text-white px-4 py-2 rounded-md font-medium text-sm transition-colors">
                  Report per Excel
                </button>
                <button data-testid="btn-report-beta" onClick={() => navigate('/report-beta')}
                  className="bg-[#F5C518] hover:bg-[#E5B418] text-gray-900 px-4 py-2 rounded-md font-bold text-sm transition-colors border border-yellow-600">
                  Report
                </button>
              </div>
              
              <div className="flex flex-wrap gap-2">
                <button data-testid="btn-versamenti" onClick={() => navigate('/versamenti')}
                  className="bg-[#60A5FA] hover:bg-[#3B82F6] text-white px-4 py-2 rounded-md font-medium text-sm transition-colors">
                  Versamenti
                </button>
                <button data-testid="btn-chiusure" onClick={() => navigate('/chiusure')}
                  className="bg-[#60A5FA] hover:bg-[#3B82F6] text-white px-4 py-2 rounded-md font-medium text-sm transition-colors">
                  Chiusure
                </button>
                <button data-testid="btn-fatture" onClick={() => navigate('/fatture')}
                  className="bg-[#60A5FA] hover:bg-[#3B82F6] text-white px-4 py-2 rounded-md font-medium text-sm transition-colors">
                  DDT
                </button>
              </div>
            </div>

            <div className="space-y-4">
              <div className="flex items-center gap-4">
                <button data-testid="btn-tablet-bollitore" onClick={() => navigate('/bollitore')} className="action-button">
                  Tablet bollitore
                </button>
                <span className="text-gray-600 text-sm">ordini scritti normalmente</span>
              </div>

              {/* Tablet Bollitore 2 */}
              {hasSecondBoiler && (
                <div className="flex items-center gap-4">
                  <button data-testid="btn-tablet-bollitore-2" onClick={() => navigate('/bollitore2')} className="action-button">
                    Tablet bollitore 2
                  </button>
                  <span className="text-gray-600 text-sm">simbolo: -</span>
                </div>
              )}
              
              <div className="flex items-center gap-4">
                <button data-testid="btn-tablet-generale" onClick={() => navigate('/generale')} className="action-button">
                  Tablet generale
                </button>
                <span className="text-gray-600 text-sm">tutti gli ordini</span>
              </div>

              {monitorCustomersEnabled && (
                <div className="flex items-center gap-4">
                  <button data-testid="btn-monitor-clienti" onClick={() => navigate('/monitor-clienti')} className="action-button">
                    Monitor clienti
                  </button>
                  <span className="text-gray-600 text-sm">monitor sala</span>
                </div>
              )}
            </div>
          </div>

          {/* Bottom Section */}
          <div className="border-t border-gray-300 pt-6 flex flex-wrap gap-3">
            <button data-testid="btn-magazzino" onClick={() => navigate('/richiesta-merce')}
              className="border border-gray-400 bg-white hover:bg-gray-50 text-gray-700 px-4 py-2 rounded-md font-medium text-sm transition-colors">
              Richiesta / Check merce dal magazzino
            </button>
            {canImpersonate && (
              <button data-testid="btn-media-locali" onClick={() => navigate('/media-locali')}
                className="border border-gray-400 bg-white hover:bg-gray-50 text-gray-700 px-4 py-2 rounded-md font-medium text-sm transition-colors">
                Numeri
              </button>
            )}
          </div>
        </div>
      </main>
    </div>
  );
};

export default HomePage;
