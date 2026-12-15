// Modifications ouvertes dans la fiche d'une publication (carte d'une plateforme, lien, droits, références) : tant qu'il
// y en a une, la fiche ne passe pas à une autre publication, qui ferait perdre la saisie en cours.
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'

type Register = () => () => void
const RegisterContext = createContext<Register>(() => () => {})
const CountContext = createContext(0)

export function EditingProvider({ children }: { children: ReactNode }) {
  const [count, setCount] = useState(0)
  const register = useCallback<Register>(() => {
    setCount(n => n + 1)
    return () => setCount(n => n - 1)
  }, [])
  return (
    <RegisterContext.Provider value={register}>
      <CountContext.Provider value={count}>{children}</CountContext.Provider>
    </RegisterContext.Provider>
  )
}

/** Signale une modification ouverte tant que `open` est vrai (et jusqu'au démontage). Sans `EditingProvider` : rien. */
export function useEditOpen(open: boolean) {
  const register = useContext(RegisterContext)
  useEffect(() => (open ? register() : undefined), [open, register])
}

/** Nombre de modifications ouvertes sous le `EditingProvider`. */
export const useOpenEdits = () => useContext(CountContext)
