import React from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowLeft } from 'lucide-react';

import Header from './Header';

// Intestazione comune alle Notifiche di Federico e alle sue pagine di controllo.
const FedericoCheckLayout = ({ icon: Icon, title, description, backTo, children }) => {
  const navigate = useNavigate();

  return (
    <div className="min-h-screen bg-[#F5F5F5]">
      <Header />
      <main className="w-full max-w-3xl mx-auto px-4 sm:px-6 py-6">
        <div className="flex items-start justify-between gap-4 mb-6">
          <div className="flex items-start gap-3">
            <div className="h-11 w-11 flex items-center justify-center bg-[#F5C518] border border-yellow-600 rounded-md shrink-0">
              <Icon size={23} className="text-gray-950" aria-hidden="true" />
            </div>
            <div>
              <h1 className="font-heading text-2xl sm:text-3xl font-bold text-gray-950 uppercase">{title}</h1>
              <p className="text-sm text-gray-600 mt-1">{description}</p>
            </div>
          </div>
          <button
            type="button"
            data-testid="notifiche-back"
            onClick={() => navigate(backTo)}
            className="inline-flex items-center gap-2 bg-gray-200 hover:bg-gray-300 text-gray-800 px-3 py-2 rounded-md font-semibold text-sm shrink-0"
          >
            <ArrowLeft size={17} aria-hidden="true" />
            <span className="hidden sm:inline">Indietro</span>
          </button>
        </div>
        {children}
      </main>
    </div>
  );
};

export const CheckError = ({ text, onRetry }) => (
  <div className="bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded-md flex items-center justify-between gap-3">
    <span>{text}</span>
    <button type="button" onClick={onRetry} className="font-bold underline">Riprova</button>
  </div>
);

export const CheckMessage = ({ children }) => (
  <p className="bg-white border border-gray-200 rounded-lg text-gray-600 py-8 px-4 text-center">{children}</p>
);

export default FedericoCheckLayout;
