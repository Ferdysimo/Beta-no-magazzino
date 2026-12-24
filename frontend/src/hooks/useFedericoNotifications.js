import { useEffect, useState } from 'react';
import axios from 'axios';

const API = `${process.env.REACT_APP_BACKEND_URL}/api`;

// Numero di notifiche che Federico non ha ancora aperto.
const useFedericoNotifications = (token, enabled) => {
  const [unread, setUnread] = useState(0);

  useEffect(() => {
    if (!enabled || !token) return undefined;
    let active = true;
    const load = () => axios.get(`${API}/federico/notifications`, {
      headers: { Authorization: `Bearer ${token}` },
    }).then(response => {
      if (active) setUnread(Number(response.data?.unread) || 0);
    }).catch(() => {});
    load();
    window.addEventListener('focus', load);
    return () => {
      active = false;
      window.removeEventListener('focus', load);
    };
  }, [enabled, token]);

  return unread;
};

export default useFedericoNotifications;
