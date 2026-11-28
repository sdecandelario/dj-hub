import { useSearchParams } from 'react-router-dom'

/** One search param of the page URL. Setting the default removes it, so plain page links stay clean. */
export function useUrlParam(key: string, fallback = ''): [string, (value: string) => void] {
  const [params, setParams] = useSearchParams()
  const set = (value: string) => setParams(prev => {
    const next = new URLSearchParams(prev)
    if (value === fallback) next.delete(key); else next.set(key, value)
    return next
  })
  return [params.get(key) ?? fallback, set]
}
