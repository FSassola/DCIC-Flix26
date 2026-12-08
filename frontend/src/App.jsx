import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import Navbar from './components/Navbar';
import SystemBanner from './components/SystemBanner';
import ToastContainer from './components/ToastContainer';
import { AppProvider } from './context/AppContext';
import AuditPage from './pages/AuditPage';
import ExplorePage from './pages/ExplorePage';
import HomePage from './pages/HomePage';
import MovieDetailPage from './pages/MovieDetailPage';

export default function App() {
  return (
    <AppProvider>
      <BrowserRouter>
        <div className="min-h-screen bg-[#0b0b0f] text-zinc-100">
          <Navbar />
          <SystemBanner />
          <Routes>
            <Route path="/" element={<HomePage />} />
            <Route path="/explore" element={<ExplorePage />} />
            <Route path="/movie/:id" element={<MovieDetailPage />} />
            {/* Ruta oculta accesible únicamente por URL directa */}
            <Route path="/audit" element={<AuditPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
          <ToastContainer />
        </div>
      </BrowserRouter>
    </AppProvider>
  );
}
