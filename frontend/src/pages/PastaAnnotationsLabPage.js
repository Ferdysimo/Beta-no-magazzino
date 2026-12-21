import React, { useCallback, useEffect, useMemo, useState } from 'react';
import axios from 'axios';
import { useNavigate } from 'react-router-dom';
import {
  ArrowLeft,
  BarChart3,
  CalendarDays,
  CircleHelp,
  ListTree,
  RefreshCw,
  Search,
  Sparkles,
  Tags,
  Users,
} from 'lucide-react';
import Header from '../components/Header';
import PastaAnnotationLearningPanel from '../components/laboratory/PastaAnnotationLearningPanel';
import PastaAnnotationTeachPanel, {
  DIMENSION_LABELS,
} from '../components/laboratory/PastaAnnotationTeachPanel';
import { useAuth } from '../contexts/AuthContext';
import {
  filterLearningSuggestions,
  filterPagerGroups,
  filterPastaAnnotations,
  filterSemanticSignals,
  filterUnknownFragments,
  formatSourceTerms,
} from '../utils/laboratory';

const API = `${process.env.REACT_APP_BACKEND_URL}/api`;

const CERTAINTY_LABELS = {
  confirmed: 'Confermato',
  literal: 'Testo letterale',
  observed_code: 'Codice osservato',
  taught: 'Insegnato da te',
};

const VIEWS = [
  { id: 'learning', label: 'Da confermare', Icon: Sparkles },
  { id: 'signals', label: 'Segnali', Icon: BarChart3 },
  { id: 'unknown', label: 'Da interpretare', Icon: CircleHelp },
  { id: 'raw', label: 'Frasi complete', Icon: ListTree },
  { id: 'groups', label: 'Probabili comande', Icon: Users },
];

const inputDate = (date) => {
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60000);
  return local.toISOString().slice(0, 10);
};

const initialPeriod = () => {
  const end = new Date();
  const start = new Date();
  start.setDate(start.getDate() - 29);
  return { start: inputDate(start), end: inputDate(end) };
};

const breakdownText = (values) => (
  Object.entries(values || {})
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
    .map(([label, count]) => `${label} ${count}`)
    .join(' / ')
);

const Examples = ({ examples }) => (
  <details>
    <summary className="cursor-pointer text-sm font-semibold text-gray-800">
      {(examples || []).length} esempi
    </summary>
    <div className="mt-2 space-y-1.5">
      {(examples || []).map((example, index) => (
        <p
          key={`${example.order_id || example.order_number}-${index}`}
          className="text-xs text-gray-600 whitespace-nowrap"
        >
          {example.business_date} / {example.location} / {example.pasta_sigla} / {example.annotation_raw}
        </p>
      ))}
    </div>
  </details>
);

const PastaAnnotationsLabPage = () => {
  const navigate = useNavigate();
  const { token } = useAuth();
  const [period, setPeriod] = useState(initialPeriod);
  const [restaurantId, setRestaurantId] = useState('');
  const [appliedFilters, setAppliedFilters] = useState(() => ({
    ...initialPeriod(),
    restaurantId: '',
    revision: 0,
  }));
  const [pasta, setPasta] = useState('');
  const [search, setSearch] = useState('');
  const [activeView, setActiveView] = useState('learning');
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [learningMessage, setLearningMessage] = useState('');
  const [savingDecision, setSavingDecision] = useState('');

  const loadData = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const response = await axios.get(`${API}/lab/pasta-annotations`, {
        headers: { Authorization: `Bearer ${token}` },
        params: {
          start_date: appliedFilters.start,
          end_date: appliedFilters.end,
          ...(appliedFilters.restaurantId
            ? { restaurant_id: appliedFilters.restaurantId }
            : {}),
        },
      });
      setData(response.data);
    } catch (requestError) {
      setError(
        requestError.response?.data?.detail
        || 'Impossibile caricare le annotazioni.',
      );
    } finally {
      setLoading(false);
    }
  }, [appliedFilters, token]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const applyFilters = useCallback(() => {
    setAppliedFilters(current => ({
      start: period.start,
      end: period.end,
      restaurantId,
      revision: current.revision + 1,
    }));
  }, [period.end, period.start, restaurantId]);

  const saveLearningDecision = useCallback(async (suggestion, decision) => {
    setSavingDecision(suggestion.id);
    setLearningMessage('');
    setError('');
    try {
      await axios.post(
        `${API}/lab/pasta-annotations/decisions`,
        {
          left_target: suggestion.left.target,
          right_target: suggestion.right.target,
          decision,
          ...(decision === 'same'
            ? { canonical_target: suggestion.suggested_canonical }
            : {}),
        },
        { headers: { Authorization: `Bearer ${token}` } },
      );
      await loadData();
      setLearningMessage(
        decision === 'same'
          ? `${suggestion.suggested_alias} ora viene letto come ${suggestion.suggested_canonical}.`
          : 'Coppia registrata come diversa: non verrà riproposta.',
      );
    } catch (requestError) {
      setError(
        requestError.response?.data?.detail
        || 'Impossibile registrare la decisione.',
      );
    } finally {
      setSavingDecision('');
    }
  }, [loadData, token]);

  const undoLearningDecision = useCallback(async (decision) => {
    const label = decision.alias_normalized
      ? `${decision.alias_normalized} diventa ${decision.canonical_normalized}`
      : `${decision.left_normalized} e ${decision.right_normalized} sono diversi`;
    if (!window.confirm(`Annullare la decisione "${label}"?`)) return;
    setSavingDecision(decision.id);
    setLearningMessage('');
    setError('');
    try {
      await axios.delete(
        `${API}/lab/pasta-annotations/decisions/${decision.id}`,
        { headers: { Authorization: `Bearer ${token}` } },
      );
      await loadData();
      setLearningMessage('Decisione annullata.');
    } catch (requestError) {
      setError(
        requestError.response?.data?.detail
        || 'Impossibile annullare la decisione.',
      );
    } finally {
      setSavingDecision('');
    }
  }, [loadData, token]);

  const updateLearning = useCallback((change) => {
    setData(current => (current ? change(current) : current));
  }, []);

  // The whole analysis is heavy: teach several words, then refresh once.
  const teachMeaning = useCallback(async (payload) => {
    setSavingDecision(payload.phrase);
    setLearningMessage('');
    setError('');
    try {
      const response = await axios.post(
        `${API}/lab/pasta-annotations/meanings`,
        payload,
        { headers: { Authorization: `Bearer ${token}` } },
      );
      const { meaning } = response.data;
      updateLearning((current) => {
        const catalog = current.learning?.meaning_catalog || [];
        const known = catalog.some(item => (
          item.dimension === meaning.dimension && item.code === meaning.code
        ));
        return {
          ...current,
          unknown_fragments: (current.unknown_fragments || []).filter(
            item => item.fragment !== meaning.phrase_normalized,
          ),
          learning: {
            ...current.learning,
            taught_meanings: [...(current.learning?.taught_meanings || []), meaning],
            meaning_catalog: known ? catalog : [...catalog, meaning],
          },
        };
      });
      setLearningMessage(
        `${meaning.phrase_normalized} vuol dire ${meaning.label}. Quando hai finito premi Aggiorna per ricalcolare i numeri.`,
      );
      return true;
    } catch (requestError) {
      const detail = requestError.response?.data?.detail;
      setError(typeof detail === 'string' ? detail : 'Impossibile salvare la sigla.');
      return false;
    } finally {
      setSavingDecision('');
    }
  }, [token, updateLearning]);

  const undoMeaning = useCallback(async (item) => {
    if (!window.confirm(`Dimenticare che ${item.phrase_normalized} vuol dire ${item.label}?`)) return;
    setSavingDecision(item.id);
    setLearningMessage('');
    setError('');
    try {
      await axios.delete(
        `${API}/lab/pasta-annotations/meanings/${item.id}`,
        { headers: { Authorization: `Bearer ${token}` } },
      );
      updateLearning(current => ({
        ...current,
        learning: {
          ...current.learning,
          taught_meanings: (current.learning?.taught_meanings || []).filter(
            taught => taught.id !== item.id,
          ),
        },
      }));
      setLearningMessage('Sigla dimenticata. Premi Aggiorna per ricalcolare i numeri.');
    } catch (requestError) {
      setError(
        requestError.response?.data?.detail
        || 'Impossibile dimenticare la sigla.',
      );
    } finally {
      setSavingDecision('');
    }
  }, [token, updateLearning]);

  const pastaOptions = useMemo(
    () => Object.keys(data?.pasta_counts || {}).sort(),
    [data],
  );
  const filteredSignals = useMemo(
    () => filterSemanticSignals(data?.signals, search, pasta),
    [data, search, pasta],
  );
  const filteredUnknowns = useMemo(
    () => filterUnknownFragments(data?.unknown_fragments, search, pasta),
    [data, search, pasta],
  );
  const filteredAnnotations = useMemo(
    () => filterPastaAnnotations(data?.annotations, search, pasta),
    [data, search, pasta],
  );
  const filteredGroups = useMemo(
    () => filterPagerGroups(data?.grouping?.examples, search, pasta),
    [data, search, pasta],
  );
  const filteredSuggestions = useMemo(
    () => filterLearningSuggestions(
      data?.learning?.suggestions,
      search,
      pasta,
    ),
    [data, search, pasta],
  );
  const displayedCount = useCallback(
    item => Number(pasta ? item.pasta_counts?.[pasta] : item.count) || 0,
    [pasta],
  );
  const displayedShare = useCallback((item) => {
    const total = Number(
      pasta
        ? data?.pasta_counts?.[pasta]
        : data?.summary?.recognized_orders,
    ) || 0;
    return total ? displayedCount(item) / total * 100 : 0;
  }, [data, displayedCount, pasta]);
  const displayedLocations = useCallback(
    item => (pasta ? item.pasta_location_counts?.[pasta] : item.location_counts) || {},
    [pasta],
  );
  const displayedExamples = useCallback(
    item => (pasta ? item.pasta_examples?.[pasta] : item.examples) || [],
    [pasta],
  );

  const summary = data?.summary || {};
  const grouping = data?.grouping || {};
  const learning = data?.learning || {};
  const viewCount = {
    learning: filteredSuggestions.length,
    signals: filteredSignals.length,
    unknown: filteredUnknowns.length,
    raw: filteredAnnotations.length,
    groups: filteredGroups.length,
  }[activeView] || 0;
  const activeViewHasContent = (
    activeView === 'learning' || activeView === 'unknown'
      ? true
      : activeView === 'groups'
      ? Number(grouping.reconstructed_group_count || 0) > 0
      : viewCount > 0
  );

  const emptyLabel = {
    learning: 'Nessuna proposta da verificare',
    signals: 'Nessun segnale nel periodo',
    raw: 'Nessuna frase completa nel periodo',
    groups: 'Nessuna comanda multipla ricostruita',
  }[activeView];

  const renderLearning = () => (
    <PastaAnnotationLearningPanel
      suggestions={filteredSuggestions}
      confirmedAliases={learning.confirmed_aliases || []}
      dismissedPairs={learning.dismissed_pairs || []}
      message={learningMessage}
      saving={Boolean(savingDecision)}
      onDecision={saveLearningDecision}
      onUndo={undoLearningDecision}
    />
  );

  const renderSignals = () => (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[1040px] text-left">
        <thead className="bg-gray-100 border-b border-gray-300">
          <tr className="text-xs uppercase text-gray-600">
            <th className="px-4 py-3 font-bold">Tipo</th>
            <th className="px-4 py-3 font-bold">Segnale</th>
            <th className="px-4 py-3 font-bold text-right">Paste</th>
            <th className="px-4 py-3 font-bold text-right">% paste</th>
            <th className="px-4 py-3 font-bold text-right">Probabili comande</th>
            <th className="px-4 py-3 font-bold">Paste coinvolte</th>
            <th className="px-4 py-3 font-bold">Locali</th>
            <th className="px-4 py-3 font-bold">Riscontri</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-gray-200">
          {filteredSignals.map(item => (
            <tr key={item.signal_key} className="align-top hover:bg-gray-50">
              <td className="px-4 py-4 text-sm font-semibold text-gray-600">
                {DIMENSION_LABELS[item.dimension] || item.dimension}
              </td>
              <td className="px-4 py-4">
                <p className="font-bold text-gray-950">{item.label}</p>
                <p className="text-xs text-gray-500 mt-1">
                  {CERTAINTY_LABELS[item.certainty] || item.certainty}
                </p>
                {(item.source_terms || []).length > 1 && (
                  <p className="text-xs text-gray-600 mt-1.5 max-w-[320px] leading-relaxed">
                    Scritto come: {formatSourceTerms(item.source_terms)}
                  </p>
                )}
              </td>
              <td className="px-4 py-4 text-right font-bold text-gray-950">
                {displayedCount(item)}
              </td>
              <td className="px-4 py-4 text-right text-gray-700">
                {displayedShare(item).toLocaleString('it-IT', { maximumFractionDigits: 2 })}%
              </td>
              <td className="px-4 py-4 text-right font-semibold text-gray-800">
                {pasta ? '-' : item.reconstructed_group_count}
              </td>
              <td className="px-4 py-4 text-sm text-gray-700">
                {breakdownText(item.pasta_counts)}
              </td>
              <td className="px-4 py-4 text-sm text-gray-700">
                {breakdownText(displayedLocations(item))}
              </td>
              <td className="px-4 py-4">
                <Examples examples={displayedExamples(item)} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );

  const renderUnknowns = () => (
    <PastaAnnotationTeachPanel
      items={filteredUnknowns.map(item => ({
        ...item,
        count: displayedCount(item),
        locations: breakdownText(displayedLocations(item)),
      }))}
      catalog={learning.meaning_catalog || []}
      taught={learning.taught_meanings || []}
      message={learningMessage}
      saving={Boolean(savingDecision)}
      renderExamples={item => <Examples examples={displayedExamples(item)} />}
      onTeach={teachMeaning}
      onUndo={undoMeaning}
    />
  );

  const renderRaw = () => (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[900px] text-left">
        <thead className="bg-gray-100 border-b border-gray-300">
          <tr className="text-xs uppercase text-gray-600">
            <th className="px-4 py-3 font-bold">Annotazione</th>
            <th className="px-4 py-3 font-bold text-right">Paste</th>
            <th className="px-4 py-3 font-bold text-right">% paste</th>
            <th className="px-4 py-3 font-bold">Paste coinvolte</th>
            <th className="px-4 py-3 font-bold">Locali</th>
            <th className="px-4 py-3 font-bold">Riscontri</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-gray-200">
          {filteredAnnotations.map(item => (
            <tr key={item.annotation} className="align-top hover:bg-gray-50">
              <td className="px-4 py-4">
                <p className="font-bold text-gray-950">{item.annotation}</p>
                {(item.raw_variants || []).length > 1 && (
                  <p className="text-xs text-gray-500 mt-1">
                    {(item.raw_variants || []).map(variant => variant.value).join(' / ')}
                  </p>
                )}
              </td>
              <td className="px-4 py-4 text-right font-bold text-gray-950">
                {displayedCount(item)}
              </td>
              <td className="px-4 py-4 text-right text-gray-700">
                {displayedShare(item).toLocaleString('it-IT', { maximumFractionDigits: 2 })}%
              </td>
              <td className="px-4 py-4 text-sm text-gray-700">
                {breakdownText(item.pasta_counts)}
              </td>
              <td className="px-4 py-4 text-sm text-gray-700">
                {breakdownText(displayedLocations(item))}
              </td>
              <td className="px-4 py-4">
                <Examples examples={displayedExamples(item)} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );

  const renderGroups = () => (
    <>
      <div className="grid grid-cols-2 lg:grid-cols-4 border-b border-gray-300">
        <div className="p-4 border-r border-gray-300">
          <p className="text-xs font-bold uppercase text-gray-500">Righe con pager</p>
          <p className="text-xl font-bold text-gray-950 mt-1">{grouping.pager_linked_rows || 0}</p>
        </div>
        <div className="p-4 lg:border-r border-gray-300">
          <p className="text-xs font-bold uppercase text-gray-500">Comande ricostruite</p>
          <p className="text-xl font-bold text-gray-950 mt-1">{grouping.reconstructed_group_count || 0}</p>
        </div>
        <div className="p-4 border-r border-t lg:border-t-0 border-gray-300">
          <p className="text-xs font-bold uppercase text-gray-500">Con piu paste</p>
          <p className="text-xl font-bold text-gray-950 mt-1">{grouping.multi_pasta_group_count || 0}</p>
        </div>
        <div className="p-4 border-t lg:border-t-0 border-gray-300">
          <p className="text-xs font-bold uppercase text-gray-500">Paste per comanda</p>
          <p className="text-xl font-bold text-gray-950 mt-1">
            {Number(grouping.average_rows_per_group || 0).toLocaleString('it-IT')}
          </p>
        </div>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[920px] text-left">
          <thead className="bg-gray-100 border-b border-gray-300">
            <tr className="text-xs uppercase text-gray-600">
              <th className="px-4 py-3 font-bold">Data</th>
              <th className="px-4 py-3 font-bold">Locale</th>
              <th className="px-4 py-3 font-bold text-right">Pager</th>
              <th className="px-4 py-3 font-bold text-right">Paste</th>
              <th className="px-4 py-3 font-bold">Composizione</th>
              <th className="px-4 py-3 font-bold">Annotazioni</th>
              <th className="px-4 py-3 font-bold">Qualita</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-200">
            {filteredGroups.length === 0 ? (
              <tr>
                <td colSpan="7" className="px-4 py-10 text-center font-semibold text-gray-500">
                  Nessuna comanda con piu paste nei riscontri disponibili
                </td>
              </tr>
            ) : filteredGroups.map(item => (
              <tr key={item.group_id} className="align-top hover:bg-gray-50">
                <td className="px-4 py-4 font-semibold text-gray-800">{item.business_date}</td>
                <td className="px-4 py-4 text-gray-700">{item.location}</td>
                <td className="px-4 py-4 text-right font-bold text-gray-950">{item.pager}</td>
                <td className="px-4 py-4 text-right font-bold text-gray-950">{item.row_count}</td>
                <td className="px-4 py-4 text-sm text-gray-700">{breakdownText(item.pasta_counts)}</td>
                <td className="px-4 py-4 text-sm text-gray-700">
                  {(item.annotations || []).filter(Boolean).join(' / ') || '-'}
                </td>
                <td className="px-4 py-4 text-sm font-semibold text-gray-700">
                  {item.confidence === 'high' ? 'Alta' : 'Media'}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );

  return (
    <div className="min-h-screen bg-[#F5F5F5]">
      <Header />

      <main className="w-full max-w-[1600px] mx-auto px-3 sm:px-6 lg:px-10 py-4 sm:py-6">
        <div className="bg-[#F5C518] border border-yellow-600 rounded-md px-4 py-2.5 mb-5 flex items-center justify-between gap-4">
          <div className="flex items-center gap-2 min-w-0">
            <Tags size={19} className="text-gray-950 shrink-0" aria-hidden="true" />
            <span className="font-bold text-sm text-gray-950 uppercase truncate">
              Laboratorio / Annotazioni paste
            </span>
          </div>
          <span className="text-xs font-semibold text-gray-800 shrink-0">
            Apprendimento assistito
          </span>
        </div>

        <div className="flex items-start justify-between gap-4 mb-5">
          <div>
            <h1 className="font-heading text-2xl sm:text-3xl font-bold text-gray-950 uppercase">
              Annotazioni paste
            </h1>
            <p className="text-sm text-gray-500 mt-1">
              Il sistema propone, tu decidi cosa significa
            </p>
          </div>
          <button
            type="button"
            onClick={() => navigate('/laboratorio')}
            className="inline-flex items-center gap-2 bg-gray-200 hover:bg-gray-300 text-gray-800 px-3 py-2 rounded-md font-semibold text-sm shrink-0"
          >
            <ArrowLeft size={17} aria-hidden="true" />
            <span className="hidden sm:inline">Laboratorio</span>
          </button>
        </div>

        <section className="border-y border-gray-300 py-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-[1fr_1fr_1.2fr_auto] gap-3 items-end">
            <label className="block">
              <span className="block text-xs font-bold text-gray-600 uppercase mb-1.5">Dal</span>
              <input
                type="date"
                value={period.start}
                max={period.end}
                onChange={(event) => setPeriod(current => ({ ...current, start: event.target.value }))}
                className="input-touch w-full"
              />
            </label>
            <label className="block">
              <span className="block text-xs font-bold text-gray-600 uppercase mb-1.5">Al</span>
              <input
                type="date"
                value={period.end}
                min={period.start}
                onChange={(event) => setPeriod(current => ({ ...current, end: event.target.value }))}
                className="input-touch w-full"
              />
            </label>
            <label className="block">
              <span className="block text-xs font-bold text-gray-600 uppercase mb-1.5">Locale</span>
              <select
                value={restaurantId}
                onChange={(event) => setRestaurantId(event.target.value)}
                className="input-touch w-full"
              >
                <option value="">Tutti i locali</option>
                {(data?.restaurants || []).map(item => (
                  <option key={item.id} value={item.id}>{item.location}</option>
                ))}
              </select>
            </label>
            <button
              type="button"
              onClick={applyFilters}
              disabled={loading}
              title="Aggiorna dati"
              aria-label="Aggiorna dati"
              className="h-[52px] w-full lg:w-[52px] inline-flex items-center justify-center bg-gray-900 hover:bg-black text-white rounded-md disabled:opacity-50"
            >
              <RefreshCw size={19} className={loading ? 'animate-spin' : ''} aria-hidden="true" />
            </button>
          </div>
        </section>

        {error && (
          <div className="mt-5 bg-red-50 border border-red-300 text-red-900 rounded-md px-4 py-3 text-sm font-semibold">
            {error}
          </div>
        )}

        <section className="grid grid-cols-2 lg:grid-cols-4 border-b border-gray-300 mt-5">
          <div className="py-4 pr-3 border-r border-gray-300">
            <p className="text-xs font-bold uppercase text-gray-500">Paste riconosciute</p>
            <p className="text-2xl font-bold text-gray-950 mt-1">{summary.recognized_orders || 0}</p>
          </div>
          <div className="py-4 px-3 lg:px-5 lg:border-r border-gray-300">
            <p className="text-xs font-bold uppercase text-gray-500">Con testo</p>
            <p className="text-2xl font-bold text-gray-950 mt-1">{summary.annotated_orders || 0}</p>
          </div>
          <div className="py-4 pr-3 lg:px-5 border-r border-gray-300 border-t lg:border-t-0">
            <p className="text-xs font-bold uppercase text-gray-500">Con segnali</p>
            <p className="text-2xl font-bold text-gray-950 mt-1">{summary.orders_with_signals || 0}</p>
          </div>
          <div className="py-4 pl-3 lg:pl-5 border-t lg:border-t-0">
            <p className="text-xs font-bold uppercase text-gray-500">Probabili comande</p>
            <p className="text-2xl font-bold text-gray-950 mt-1">{grouping.reconstructed_group_count || 0}</p>
          </div>
        </section>

        <div className="mt-5 flex flex-col md:flex-row md:items-end gap-3">
          <label className="block flex-1">
            <span className="block text-xs font-bold text-gray-600 uppercase mb-1.5">Cerca</span>
            <div className="relative">
              <Search
                size={18}
                className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400"
                aria-hidden="true"
              />
              <input
                type="search"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                className="input-touch w-full pl-10"
              />
            </div>
          </label>
          <label className="block md:w-64">
            <span className="block text-xs font-bold text-gray-600 uppercase mb-1.5">Pasta</span>
            <select
              value={pasta}
              onChange={(event) => setPasta(event.target.value)}
              className="input-touch w-full"
            >
              <option value="">Tutte le paste</option>
              {pastaOptions.map(sigla => (
                <option key={sigla} value={sigla}>{sigla}</option>
              ))}
            </select>
          </label>
        </div>

        <div className="mt-5 border-b border-gray-300 flex items-end justify-between gap-4 overflow-x-auto">
          <div className="flex min-w-max" role="tablist" aria-label="Vista annotazioni">
            {VIEWS.map(({ id, label, Icon }) => (
              <button
                key={id}
                type="button"
                role="tab"
                aria-selected={activeView === id}
                onClick={() => setActiveView(id)}
                className={`h-11 px-3 sm:px-4 inline-flex items-center gap-2 border-b-2 text-sm font-bold ${
                  activeView === id
                    ? 'border-gray-950 text-gray-950'
                    : 'border-transparent text-gray-500 hover:text-gray-800'
                }`}
              >
                <Icon size={17} aria-hidden="true" />
                {label}
              </button>
            ))}
          </div>
          <span className="pb-3 text-sm font-semibold text-gray-500 whitespace-nowrap">
            {viewCount} voci
          </span>
        </div>

        <section className="mt-3 bg-white border border-gray-300 rounded-md overflow-hidden">
          {loading ? (
            <div className="min-h-[280px] flex items-center justify-center">
              <RefreshCw size={26} className="animate-spin text-gray-500" aria-label="Caricamento" />
            </div>
          ) : !activeViewHasContent ? (
            <div className="min-h-[240px] flex flex-col items-center justify-center text-center px-6">
              <CalendarDays size={30} className="text-gray-400" aria-hidden="true" />
              <p className="mt-3 font-semibold text-gray-700">{emptyLabel}</p>
            </div>
          ) : (
            <>
              {activeView === 'learning' && renderLearning()}
              {activeView === 'signals' && renderSignals()}
              {activeView === 'unknown' && renderUnknowns()}
              {activeView === 'raw' && renderRaw()}
              {activeView === 'groups' && renderGroups()}
            </>
          )}
        </section>

        <div className="mt-4 text-xs text-gray-500 flex flex-wrap items-center justify-between gap-3">
          <span>
            Parser v{data?.parser_version || 1} / regole v{data?.ruleset_version || 1}
            {' / '}apprendimento v{learning.version || 1}
          </span>
          <span>
            Gruppi pager v{grouping.rule_version || 1} / ricostruzioni non autoritative
          </span>
        </div>
      </main>
    </div>
  );
};

export default PastaAnnotationsLabPage;
