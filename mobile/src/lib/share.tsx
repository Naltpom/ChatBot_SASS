// « Partager → Chapote CM » depuis la galerie (app installée seulement : Expo Go n'a pas ce module).
// La vidéo partagée ouvre la nouvelle publication avec ce fichier.
import Constants, { ExecutionEnvironment } from 'expo-constants'
import { createContext, useContext, useEffect, type ReactNode } from 'react'
import { partageRecu } from './analytics'

export interface SharedFile { path: string; mimeType?: string | null; fileName?: string | null; size?: number | null; duration?: number | null }
interface ShareCtx { file: SharedFile | null; reset: () => void }
const Ctx = createContext<ShareCtx>({ file: null, reset: () => {} })
export const shareAvailable = Constants.executionEnvironment !== ExecutionEnvironment.StoreClient

function Inner({ children, mod }: { children: ReactNode; mod: typeof import('expo-share-intent') }) {
  const { shareIntent, resetShareIntent } = mod.useShareIntentContext()
  const files = (shareIntent?.files || []) as SharedFile[]
  const file = files.find(f => (f.mimeType || '').startsWith('video/')) || null
  // Mesure d'audience : une vidéo reçue par « Partager » (une fois par fichier ; ni nom ni chemin envoyés).
  useEffect(() => { if (file?.path) partageRecu(file.path, { type: 'video' }) }, [file?.path])
  return <Ctx.Provider value={{ file, reset: resetShareIntent }}>{children}</Ctx.Provider>
}

export function ShareProvider({ children }: { children: ReactNode }) {
  if (!shareAvailable) return <>{children}</>
  // eslint-disable-next-line @typescript-eslint/no-require-imports -- expo-share-intent absent d'Expo Go : chargé seulement quand shareAvailable le permet, un import statique planterait au chargement
  const mod = require('expo-share-intent')
  return <mod.ShareIntentProvider options={{ resetOnBackground: false }}><Inner mod={mod}>{children}</Inner></mod.ShareIntentProvider>
}

export const useSharedVideo = () => useContext(Ctx)
