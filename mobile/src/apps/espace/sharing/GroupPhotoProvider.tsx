// Source des photos de groupe (ui/GroupAvatar) : comptes et groupes de la session, photos envoyées lues avec ses
// en-têtes.
import { useMemo, type ReactNode } from 'react'
import { API_URL, authHeaders } from '../../../lib/http'
import { useSession } from '../../../lib/session'
import { GroupPhotoContext, type GroupPhotoSource } from '../../../ui/GroupAvatar'

const headers = () => authHeaders()

export function GroupPhotoProvider({ children }: { children: ReactNode }) {
  const { accounts, groups } = useSession()
  const value = useMemo<GroupPhotoSource>(() => ({ accounts, groups, apiUrl: API_URL, headers }), [accounts, groups])
  return <GroupPhotoContext.Provider value={value}>{children}</GroupPhotoContext.Provider>
}
