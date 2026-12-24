import React from 'react';

const NotificationBadge = ({ count }) => (count > 0 ? (
  <span
    data-testid="notification-badge"
    aria-label={count === 1 ? '1 notifica nuova' : `${count} notifiche nuove`}
    className="inline-flex items-center justify-center min-w-6 h-6 px-1.5 rounded-full bg-red-600 text-white text-xs font-bold shrink-0"
  >
    {count}
  </span>
) : null);

export default NotificationBadge;
