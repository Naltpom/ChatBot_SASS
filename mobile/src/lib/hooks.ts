import { useState } from 'react'

export function useChanged(...values: unknown[]): boolean {
  const [seen, setSeen] = useState(values)
  const changed = seen.length !== values.length || seen.some((v, i) => !Object.is(v, values[i]))
  if (changed) setSeen(values)
  return changed
}

export function useChangedOrMount(...values: unknown[]): boolean {
  const [seen, setSeen] = useState<unknown[] | null>(null)
  const changed = seen === null || seen.length !== values.length || seen.some((v, i) => !Object.is(v, values[i]))
  if (changed) setSeen(values)
  return changed
}
