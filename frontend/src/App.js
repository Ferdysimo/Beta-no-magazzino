import React from 'react';
import "@/App.css";
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { AuthProvider, useAuth } from './contexts/AuthContext';
import { OrderProvider } from './contexts/OrderContext';
import LoginPage from './pages/LoginPage';
import HomePage from './pages/HomePage';
import CassaPage from './pages/CassaPage';
import BollitorePage from './pages/BollitorePage';
import GeneralePage from './pages/GeneralePage';
import ReportPage from './pages/ReportPage';
import ReportExcelPage from './pages/ReportExcelPage';
import FatturePage from './pages/FatturePage';
import VersamentiPage from './pages/VersamentiPage';
import ChiusurePage from './pages/ChiusurePage';
import BollitorePage2 from './pages/BollitorePage2';
import MonitorClientiPage from './pages/MonitorClientiPage';
import MagazzinierePage from './pages/MagazzinierePage';
import ProdottiMagazzinoPage from './pages/ProdottiMagazzinoPage';
import MediaLocaliPage from './pages/MediaLocaliPage';
import DiagnosticaLivePage from './pages/DiagnosticaLivePage';
import ControlloCaricamentiPage from './pages/ControlloCaricamentiPage';
import GeneraleHideLogPage from './pages/GeneraleHideLogPage';
import AdminFattureGlobaliPage from './pages/AdminFattureGlobaliPage';
import MagazzinoBevandePage from './pages/MagazzinoBevandePage';
import StoricoBevandePage from './pages/StoricoBevandePage';
import RichiestaMercePage from './pages/RichiestaMercePage';
import NuovaRichiestaPage from './pages/NuovaRichiestaPage';
import DDTViewPage from './pages/DDTViewPage';
import MagazzinoRichiestePage from './pages/MagazzinoRichiestePage';
import CarichiMagazzinoPage from './pages/CarichiMagazzinoPage';
import NuovoCaricoPage from './pages/NuovoCaricoPage';
import InventarioPage from './pages/InventarioPage';
import AnalisiPage from './pages/AnalisiPage';
import AnalisiAnnualePage from './pages/AnalisiAnnualePage';
import CronologiaMovimentiPage from './pages/CronologiaMovimentiPage';
import ReportBetaPage from './pages/ReportBetaPage';
import ReportIeriPage from './pages/ReportIeriPage';
import AuditCassaPage from './pages/AuditCassaPage';
import ChiusureExcelPage from './pages/ChiusureExcelPage';
import DizionarioPastePage from './pages/DizionarioPastePage';
import DizionarioBevandePage from './pages/DizionarioBevandePage';
import CreaLocaliPage from './pages/CreaLocaliPage';
import LaboratorioPage from './pages/LaboratorioPage';
import ScannerDocumentiLabPage from './pages/ScannerDocumentiLabPage';
import PastaAnnotationsLabPage from './pages/PastaAnnotationsLabPage';
import ControlliTrasportiPage from './pages/ControlliTrasportiPage';
import RichiesteCancellatePage from './pages/RichiesteCancellatePage';
import FotografieMagazzinoPage from './pages/FotografieMagazzinoPage';
import ReportSpicciGlobalePage from './pages/ReportSpicciGlobalePage';
import SimoneHubPage from './pages/SimoneHubPage';
import FedericoHubPage from './pages/FedericoHubPage';
import NotificheFedericoPage from './pages/NotificheFedericoPage';
import ControlloVersamentiPage from './pages/ControlloVersamentiPage';
import ControlloArrotondamentiPage from './pages/ControlloArrotondamentiPage';
import UpdateBanner from './components/UpdateBanner';
import FrontendDiagnostics from './components/FrontendDiagnostics';
import RouteScrollRestoration from './components/RouteScrollRestoration';
import { canAccessLaboratory } from './utils/laboratory';

// Protected Route Component
const ProtectedRoute = ({ children }) => {
  const { token, loading } = useAuth();
  
  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[#F5F5F5]">
        <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-[#F5C518]"></div>
      </div>
    );
  }
  
  if (!token) {
    return <Navigate to="/" replace />;
  }
  
  return <OrderProvider>{children}</OrderProvider>;
};

// Public Route - redirect to home if logged in
const PublicRoute = ({ children }) => {
  const { token, loading } = useAuth();
  
  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[#F5F5F5]">
        <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-[#F5C518]"></div>
      </div>
    );
  }
  
  if (token) {
    return <Navigate to="/home" replace />;
  }
  
  return children;
};

const SimoneOnlyRoute = ({ children }) => {
  const { restaurant } = useAuth();

  if (!canAccessLaboratory(restaurant)) {
    return <Navigate to="/home" replace />;
  }

  return children;
};

const TransportChecksRoute = ({ children }) => {
  const { restaurant } = useAuth();

  if (!['admin', 'magazzino'].includes(restaurant?.role)) {
    return <Navigate to="/home" replace />;
  }

  return children;
};

const UploadMonitorRoute = ({ children }) => {
  const { restaurant } = useAuth();
  const allowed = (
    (restaurant?.username === 'Simone' && restaurant?.role === 'admin')
    || (restaurant?.username === 'Federico' && restaurant?.role === 'supervisor')
  );

  if (!allowed) {
    return <Navigate to="/home" replace />;
  }

  return children;
};

const FedericoOnlyRoute = ({ children }) => {
  const { isFederico } = useAuth();

  if (!isFederico) {
    return <Navigate to="/home" replace />;
  }

  return children;
};

function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={
        <PublicRoute>
          <LoginPage />
        </PublicRoute>
      } />
      <Route path="/home" element={
        <ProtectedRoute>
          <HomePage />
        </ProtectedRoute>
      } />
      <Route path="/cassa" element={
        <ProtectedRoute>
          <CassaPage />
        </ProtectedRoute>
      } />
      <Route path="/bollitore" element={
        <ProtectedRoute>
          <BollitorePage />
        </ProtectedRoute>
      } />
      <Route path="/generale" element={
        <ProtectedRoute>
          <GeneralePage />
        </ProtectedRoute>
      } />
      <Route path="/report" element={
        <ProtectedRoute>
          <ReportPage />
        </ProtectedRoute>
      } />
      <Route path="/report-excel" element={
        <ProtectedRoute>
          <ReportExcelPage />
        </ProtectedRoute>
      } />
      <Route path="/report-beta" element={
        <ProtectedRoute>
          <ReportBetaPage />
        </ProtectedRoute>
      } />
      <Route path="/report-ieri" element={
        <ProtectedRoute>
          <ReportIeriPage />
        </ProtectedRoute>
      } />
      <Route path="/audit-cassa" element={
        <ProtectedRoute>
          <AuditCassaPage />
        </ProtectedRoute>
      } />
      <Route path="/fatture" element={
        <ProtectedRoute>
          <FatturePage />
        </ProtectedRoute>
      } />
      <Route path="/versamenti" element={
        <ProtectedRoute>
          <VersamentiPage />
        </ProtectedRoute>
      } />
      <Route path="/chiusure" element={
        <ProtectedRoute>
          <ChiusurePage />
        </ProtectedRoute>
      } />
      <Route path="/bollitore2" element={
        <ProtectedRoute>
          <BollitorePage2 />
        </ProtectedRoute>
      } />
      <Route path="/monitor-clienti" element={
        <ProtectedRoute>
          <MonitorClientiPage />
        </ProtectedRoute>
      } />
      <Route path="/magazzino" element={
        <ProtectedRoute>
          <MagazzinierePage />
        </ProtectedRoute>
      } />
      <Route path="/magazzino/prodotti" element={
        <ProtectedRoute>
          <ProdottiMagazzinoPage />
        </ProtectedRoute>
      } />
      <Route path="/magazzino/richieste-in-arrivo" element={
        <ProtectedRoute>
          <MagazzinoRichiestePage />
        </ProtectedRoute>
      } />
      <Route path="/magazzino/carichi" element={
        <ProtectedRoute>
          <CarichiMagazzinoPage />
        </ProtectedRoute>
      } />
      <Route path="/magazzino/carichi/nuovo" element={
        <ProtectedRoute>
          <NuovoCaricoPage />
        </ProtectedRoute>
      } />
      <Route path="/magazzino/carichi/:id/modifica" element={
        <ProtectedRoute>
          <NuovoCaricoPage />
        </ProtectedRoute>
      } />
      <Route path="/magazzino/inventario" element={
        <ProtectedRoute>
          <InventarioPage />
        </ProtectedRoute>
      } />
      <Route path="/magazzino/analisi" element={
        <ProtectedRoute>
          <AnalisiPage />
        </ProtectedRoute>
      } />
      <Route path="/magazzino/cronologia" element={
        <ProtectedRoute>
          <CronologiaMovimentiPage />
        </ProtectedRoute>
      } />
      <Route path="/richiesta-merce" element={
        <ProtectedRoute>
          <RichiestaMercePage />
        </ProtectedRoute>
      } />
      <Route path="/richiesta-merce/nuova" element={
        <ProtectedRoute>
          <NuovaRichiestaPage />
        </ProtectedRoute>
      } />
      <Route path="/richiesta-merce/:id/modifica" element={
        <ProtectedRoute>
          <NuovaRichiestaPage />
        </ProtectedRoute>
      } />
      <Route path="/ddt/:id" element={
        <ProtectedRoute>
          <DDTViewPage />
        </ProtectedRoute>
      } />
      <Route path="/media-locali" element={
        <ProtectedRoute>
          <MediaLocaliPage />
        </ProtectedRoute>
      } />
      <Route path="/analisi-mensile" element={
        <ProtectedRoute>
          <AnalisiAnnualePage />
        </ProtectedRoute>
      } />
      <Route path="/diagnostica" element={
        <ProtectedRoute>
          <DiagnosticaLivePage />
        </ProtectedRoute>
      } />
      <Route path="/controllo-caricamenti" element={
        <ProtectedRoute>
          <UploadMonitorRoute>
            <ControlloCaricamentiPage />
          </UploadMonitorRoute>
        </ProtectedRoute>
      } />
      <Route path="/federico/report-spicci-globale" element={
        <ProtectedRoute>
          <FedericoOnlyRoute>
            <ReportSpicciGlobalePage />
          </FedericoOnlyRoute>
        </ProtectedRoute>
      } />
      <Route path="/federico/controlli" element={
        <ProtectedRoute>
          <FedericoOnlyRoute>
            <FedericoHubPage section="controlli" />
          </FedericoOnlyRoute>
        </ProtectedRoute>
      } />
      <Route path="/federico/notifiche" element={
        <ProtectedRoute>
          <FedericoOnlyRoute>
            <NotificheFedericoPage />
          </FedericoOnlyRoute>
        </ProtectedRoute>
      } />
      <Route path="/federico/notifiche/versamenti" element={
        <ProtectedRoute>
          <FedericoOnlyRoute>
            <ControlloVersamentiPage />
          </FedericoOnlyRoute>
        </ProtectedRoute>
      } />
      <Route path="/federico/notifiche/arrotondamenti" element={
        <ProtectedRoute>
          <FedericoOnlyRoute>
            <ControlloArrotondamentiPage />
          </FedericoOnlyRoute>
        </ProtectedRoute>
      } />
      <Route path="/federico/impostazioni-prezzi" element={
        <ProtectedRoute>
          <FedericoOnlyRoute>
            <FedericoHubPage section="prezzi" />
          </FedericoOnlyRoute>
        </ProtectedRoute>
      } />
      <Route path="/cestino-generale" element={
        <ProtectedRoute>
          <GeneraleHideLogPage />
        </ProtectedRoute>
      } />
      <Route path="/admin/fatture-globale" element={
        <ProtectedRoute>
          <AdminFattureGlobaliPage />
        </ProtectedRoute>
      } />
      <Route path="/admin/controlli-trasporti" element={
        <ProtectedRoute>
          <TransportChecksRoute>
            <ControlliTrasportiPage />
          </TransportChecksRoute>
        </ProtectedRoute>
      } />
      <Route path="/magazzino-bevande" element={
        <ProtectedRoute>
          <MagazzinoBevandePage />
        </ProtectedRoute>
      } />
      <Route path="/magazzino-bevande/storico" element={
        <ProtectedRoute>
          <StoricoBevandePage />
        </ProtectedRoute>
      } />
      <Route path="/chiusure-excel" element={
        <ProtectedRoute>
          <ChiusureExcelPage />
        </ProtectedRoute>
      } />
      <Route path="/dizionario-paste" element={
        <ProtectedRoute>
          <DizionarioPastePage />
        </ProtectedRoute>
      } />
      <Route path="/dizionario-bevande" element={
        <ProtectedRoute>
          <DizionarioBevandePage />
        </ProtectedRoute>
      } />
      <Route path="/simone/crea-locali" element={
        <ProtectedRoute>
          <SimoneOnlyRoute>
            <CreaLocaliPage />
          </SimoneOnlyRoute>
        </ProtectedRoute>
      } />
      <Route path="/simone/controlli-magazzino" element={
        <ProtectedRoute>
          <SimoneOnlyRoute>
            <SimoneHubPage section="magazzino" />
          </SimoneOnlyRoute>
        </ProtectedRoute>
      } />
      <Route path="/simone/audit-sistema" element={
        <ProtectedRoute>
          <SimoneOnlyRoute>
            <SimoneHubPage section="audit" />
          </SimoneOnlyRoute>
        </ProtectedRoute>
      } />
      <Route path="/simone/impostazioni" element={
        <ProtectedRoute>
          <SimoneOnlyRoute>
            <SimoneHubPage section="impostazioni" />
          </SimoneOnlyRoute>
        </ProtectedRoute>
      } />
      <Route path="/simone/richieste-cancellate" element={
        <ProtectedRoute>
          <SimoneOnlyRoute>
            <RichiesteCancellatePage />
          </SimoneOnlyRoute>
        </ProtectedRoute>
      } />
      <Route path="/simone/fotografie-magazzino" element={
        <ProtectedRoute>
          <SimoneOnlyRoute>
            <FotografieMagazzinoPage />
          </SimoneOnlyRoute>
        </ProtectedRoute>
      } />
      <Route path="/laboratorio" element={
        <ProtectedRoute>
          <SimoneOnlyRoute>
            <LaboratorioPage />
          </SimoneOnlyRoute>
        </ProtectedRoute>
      } />
      <Route path="/laboratorio/scanner-documenti" element={
        <ProtectedRoute>
          <SimoneOnlyRoute>
            <ScannerDocumentiLabPage />
          </SimoneOnlyRoute>
        </ProtectedRoute>
      } />
      <Route path="/laboratorio/annotazioni-paste" element={
        <ProtectedRoute>
          <SimoneOnlyRoute>
            <PastaAnnotationsLabPage />
          </SimoneOnlyRoute>
        </ProtectedRoute>
      } />
    </Routes>
  );
}

function App() {
  return (
    <div className="App">
      <UpdateBanner />
      <BrowserRouter>
        <RouteScrollRestoration />
        <AuthProvider>
          <FrontendDiagnostics />
          <AppRoutes />
        </AuthProvider>
      </BrowserRouter>
    </div>
  );
}

export default App;
