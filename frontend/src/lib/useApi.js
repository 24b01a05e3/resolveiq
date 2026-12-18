import { useCallback, useEffect, useRef, useState } from 'react'
import { errorMessage } from '../api/client'

// Small data-loading hook: { data, error, loading, updatedAt, reload }.
export function useApi(fn, deps = []) {
  const [state, setState] = useState({ data: null, error: null, loading: true, updatedAt: null })
  const fnRef = useRef(fn)
  fnRef.current = fn

  const reload = useCallback(async ({ silent = false } = {}) => {
    if (!silent) setState((s) => ({ ...s, loading: true }))
    try {
      const data = await fnRef.current()
      setState({ data, error: null, loading: false, updatedAt: new Date() })
      return data
    } catch (err) {
      setState((s) => ({ ...s, error: errorMessage(err), loading: false }))
      return null
    }
  }, [])

  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { reload() }, deps)
  return { ...state, reload }
}

export const fmtDate = (iso) => (iso ? new Date(iso).toLocaleString() : '-')
export const fmtPct = (v) => (v == null ? '-' : `${Math.round(v * 100)}%`)
export const fmtNum = (v, d = 2) => (v == null ? '-' : Number(v).toFixed(d))
