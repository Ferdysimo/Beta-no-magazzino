import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext';
import { ArrowRight, Eye, EyeOff, Loader2, Lock, User } from 'lucide-react';

import { APP_VERSION } from '../components/Header';
import logo from '../assets/login/logo.svg';

const LoginPage = () => {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const { login } = useAuth();
  const navigate = useNavigate();

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setLoading(true);

    try {
      await login(username, password);
      navigate('/home');
    } catch (err) {
      setError(err.response?.data?.detail || 'Credenziali non valide');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="login-page relative overflow-hidden flex items-center justify-center px-6 py-8">
      <div className="login-pasta" aria-hidden="true" />

      <div className="relative z-10 w-full max-w-[440px]">
        <h1>
          <img src={logo} alt="Pastasciutta Roma" className="w-[86%] mx-auto" />
        </h1>

        <form onSubmit={handleSubmit} className="mt-7">
          {error && (
            <div
              data-testid="login-error"
              className="mb-5 bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded-xl text-sm"
            >
              {error}
            </div>
          )}

          <label htmlFor="login-username" className="login-label">
            Nome utente
          </label>
          <div className="relative mb-6">
            <User className="login-icon" size={26} aria-hidden="true" />
            <input
              id="login-username"
              name="username"
              autoComplete="username"
              data-testid="login-username"
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="login-input pr-4"
              required
            />
          </div>

          <label htmlFor="login-password" className="login-label">
            Password
          </label>
          <div className="relative mb-8">
            <Lock className="login-icon" size={26} aria-hidden="true" />
            <input
              id="login-password"
              name="password"
              autoComplete="current-password"
              data-testid="login-password"
              type={showPassword ? 'text' : 'password'}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="login-input pr-14"
              required
            />
            <button
              type="button"
              onClick={() => setShowPassword(!showPassword)}
              aria-label={showPassword ? 'Nascondi password' : 'Mostra password'}
              className="absolute right-1.5 top-1/2 -translate-y-1/2 h-11 w-11 flex items-center justify-center rounded-lg text-[#302E2C] hover:text-black"
            >
              {showPassword ? <EyeOff size={26} /> : <Eye size={26} />}
            </button>
          </div>

          <button
            data-testid="login-submit"
            type="submit"
            disabled={loading}
            className="login-submit"
          >
            {loading ? (
              <>
                <Loader2 className="animate-spin" size={26} />
                Accesso...
              </>
            ) : (
              <>
                Accedi
                <ArrowRight className="absolute right-5" size={30} aria-hidden="true" />
              </>
            )}
          </button>
        </form>

        <p className="text-center text-[#7A7771] text-xs mt-6">
          © 2026 Pastasciutta Srl — v{APP_VERSION}
        </p>
      </div>
    </div>
  );
};

export default LoginPage;
