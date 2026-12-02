'use client';
import {useCallback, useEffect, useState} from 'react';

export class ApiError extends Error {
  constructor(message: string, public status: number) {
    super(message);
  }
}

type RequestOptions = {method?: string; body?: unknown; signal?: AbortSignal};
export type Api = <T = unknown>(path: string, options?: RequestOptions) => Promise<T>;

export function createApi(credential: string, onUnauthorized: () => void): Api {
  return async <T,>(path: string, options: RequestOptions = {}): Promise<T> => {
    const hasBody = options.body !== undefined;
    const response = await fetch(`/api/v1/${path}`, {
      method: options.method ?? 'GET',
      headers: {Authorization: `Basic ${credential}`, ...(hasBody ? {'Content-Type': 'application/json'} : {})},
      body: hasBody ? JSON.stringify(options.body) : undefined,
      signal: options.signal,
    });
    if (response.status === 401) {
      onUnauthorized();
      throw new ApiError('Sessão expirada ou credenciais inválidas. Entre novamente.', 401);
    }
    if (!response.ok) {
      let detail = 'Não foi possível concluir a operação.';
      try {
        const data = await response.json();
        if (typeof data.detail === 'string') detail = data.detail;
        else if (Array.isArray(data.detail)) detail = 'Verifique os campos informados.';
      } catch {
        /* non-JSON error body */
      }
      throw new ApiError(detail, response.status);
    }
    return (response.status === 204 ? null : await response.json()) as T;
  };
}

/** Loads a resource, aborting stale requests when the path changes. */
export function useResource<T>(api: Api, path: string | null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(Boolean(path));
  const [version, setVersion] = useState(0);
  useEffect(() => {
    if (!path) {
      setData(null);
      setLoading(false);
      return;
    }
    const controller = new AbortController();
    setLoading(true);
    setError('');
    api<T>(path, {signal: controller.signal})
      .then(value => {
        if (!controller.signal.aborted) setData(value);
      })
      .catch((e: Error) => {
        if (!controller.signal.aborted && e.name !== 'AbortError') setError(e.message);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [api, path, version]);
  const reload = useCallback(() => setVersion(v => v + 1), []);
  return {data, error, loading, reload, setData};
}
