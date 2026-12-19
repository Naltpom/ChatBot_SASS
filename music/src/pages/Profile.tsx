// Profil public d'un joueur (music.chapote.fr/u/:handle) : ses partitions partagées et l'ouverture dans l'app.
import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { call } from '../api'
import { Center } from '../components/ui'
import { useI18n, type Lang } from '../i18n'

interface Post { id: number; title: string; instrument: string; votes: number; level: number | null }
interface Profile { handle: string; display_name: string; bio: string; posts: number; latest: Post[] }

const TEXT: Record<Lang, { kicker: string; posts: (n: number) => string; open: string; get: string; latest: string
  empty: string; gone: string; likes: (n: number) => string; level: (n: number) => string }> = {
  en: { kicker: 'Ghost Hands player', posts: n => `${n} shared sheet${n > 1 ? 's' : ''}`, open: 'Open in the app',
    get: 'Get the app', latest: 'Shared sheets', empty: 'Nothing shared yet.', gone: 'This profile does not exist.',
    likes: n => `${n} like${n > 1 ? 's' : ''}`, level: n => `Level ${n}` },
  fr: { kicker: 'Joueur Ghost Hands', posts: n => `${n} partition${n > 1 ? 's' : ''} partagée${n > 1 ? 's' : ''}`,
    open: 'Ouvrir dans l’app', get: 'Obtenir l’app', latest: 'Partitions partagées', empty: 'Rien de partagé pour l’instant.',
    gone: 'Ce profil n’existe pas.', likes: n => `${n} j’aime`, level: n => `Niveau ${n}` },
  es: { kicker: 'Jugador de Ghost Hands', posts: n => `${n} partitura${n > 1 ? 's' : ''} compartida${n > 1 ? 's' : ''}`,
    open: 'Abrir en la app', get: 'Obtener la app', latest: 'Partituras compartidas', empty: 'Nada compartido todavía.',
    gone: 'Este perfil no existe.', likes: n => `${n} me gusta`, level: n => `Nivel ${n}` },
  ru: { kicker: 'Игрок Ghost Hands', posts: n => `Партитур: ${n}`, open: 'Открыть в приложении', get: 'Скачать приложение',
    latest: 'Партитуры', empty: 'Пока ничего нет.', gone: 'Такого профиля нет.', likes: n => `Лайков: ${n}`,
    level: n => `Уровень ${n}` },
}

export default function ProfilePage() {
  const { handle = '' } = useParams()
  const { lang, t: base } = useI18n()
  const t = TEXT[lang]
  const [p, setP] = useState<Profile | null>(null)
  const [gone, setGone] = useState(false)

  useEffect(() => {
    setP(null)
    setGone(false)
    call<Profile>(`/api/music/app/users/${encodeURIComponent(handle)}`).then(d => {
      setP(d)
      document.title = `${d.display_name} (@${d.handle}) · Ghost Hands`
    }, () => setGone(true))
  }, [handle])

  if (gone) return <Center><p>{t.gone}</p><Link to="/">{base.backHome}</Link></Center>
  if (!p) return <Center>{base.loading}</Center>

  return (
    <main className="profile-page">
      <p className="eyebrow">{t.kicker}</p>
      <h1>{p.display_name}</h1>
      <p className="muted">@{p.handle} · {t.posts(p.posts)}</p>
      {p.bio && <p className="profile-bio">{p.bio}</p>}
      <div className="profile-actions">
        <a className="btn" href={`ghosthands://u/${encodeURIComponent(p.handle)}`}>{t.open}</a>
        <Link className="btn ghost" to="/beta">{t.get}</Link>
      </div>
      <h2>{t.latest}</h2>
      {p.latest.length === 0 ? <p className="muted">{t.empty}</p> : <ul className="profile-posts">
        {p.latest.map(s => <li key={s.id}>
          <b>{s.title}</b>
          <span className="muted">{s.instrument}{s.level ? ` · ${t.level(s.level)}` : ''} · {t.likes(s.votes)}</span>
        </li>)}
      </ul>}
    </main>
  )
}
