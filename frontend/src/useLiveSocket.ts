import { useEffect, useRef, useState } from 'react';
import { API_BASE } from './api';

export type ConnectionState = 'live' | 'reconnecting' | 'offline';

interface LiveMessage {
  type: string;
  date: string | null;
  payload: Record<string, unknown>;
  ts: string;
}

export function useLiveSocket(date: string, onEvent: (msg: LiveMessage) => void) {
  const [connState, setConnState] = useState<ConnectionState>(
    typeof navigator !== 'undefined' && !navigator.onLine ? 'offline' : 'reconnecting'
  );
  const onEventRef = useRef(onEvent);
  onEventRef.current = onEvent;

  useEffect(() => {
    let closed = false;
    let ws: WebSocket | null = null;
    let reconnectTimer: number | null = null;
    let pingTimer: number | null = null;
    let attempt = 0;

    const handleOnline = () => {
      setConnState('reconnecting');
      connect();
    };
    const handleOffline = () => {
      setConnState('offline');
    };

    const connect = () => {
      if (closed || !navigator.onLine) {
        setConnState('offline');
        return;
      }
      let url: string;
      if (API_BASE) {
        const wsBase = API_BASE.replace(/^https:/i, 'wss:').replace(/^http:/i, 'ws:');
        url = `${wsBase}/ws/live?date=${encodeURIComponent(date)}`;
      } else {
        const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
        url = `${proto}//${window.location.host}/ws/live?date=${encodeURIComponent(date)}`;
      }
      try {
        ws = new WebSocket(url);
      } catch {
        scheduleReconnect();
        return;
      }

      ws.onopen = () => {
        attempt = 0;
        setConnState('live');
        pingTimer = window.setInterval(() => {
          if (ws && ws.readyState === WebSocket.OPEN) {
            ws.send('ping');
          }
        }, 25000);
      };

      ws.onmessage = (ev) => {
        try {
          const parsed = JSON.parse(ev.data) as LiveMessage;
          if (parsed.type !== 'pong') {
            onEventRef.current(parsed);
          }
        } catch {
          // ignore malformed messages
        }
      };

      ws.onclose = () => {
        if (pingTimer) {
          window.clearInterval(pingTimer);
          pingTimer = null;
        }
        if (!closed) {
          scheduleReconnect();
        }
      };

      ws.onerror = () => {
        ws?.close();
      };
    };

    const scheduleReconnect = () => {
      if (closed) return;
      if (!navigator.onLine) {
        setConnState('offline');
        return;
      }
      setConnState('reconnecting');
      const delay = Math.min(1000 * Math.pow(1.6, attempt), 8000);
      attempt += 1;
      reconnectTimer = window.setTimeout(connect, delay);
    };

    window.addEventListener('online', handleOnline);
    window.addEventListener('offline', handleOffline);
    connect();

    return () => {
      closed = true;
      window.removeEventListener('online', handleOnline);
      window.removeEventListener('offline', handleOffline);
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      if (pingTimer) window.clearInterval(pingTimer);
      ws?.close();
    };
  }, [date]);

  return connState;
}
