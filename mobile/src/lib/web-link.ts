// Page du site ouverte dans le navigateur, connectée au même compte.
import * as WebBrowser from 'expo-web-browser'
import { API_URL, call } from './http'

/** Ouvre une page d'administration du site dans le navigateur, connecté au même compte (lien à usage unique). */
export async function openOnSite(path: string) {
  const target = `${API_URL}${path}`
  let url = target
  try {
    const { path: link } = await call<{ path: string }>('/api/cm/mobile/web-link', { method: 'POST', body: JSON.stringify({ next: target }) })
    url = `${API_URL}${link}`
  } catch { /* lien direct : le site demandera la connexion */ }
  await WebBrowser.openBrowserAsync(url)
}
