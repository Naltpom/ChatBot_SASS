import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { call } from '../api'
import { useI18n, type Lang } from '../i18n'

interface Entry { rank: number; handle: string; score: number; stars: number }
interface Board { total: number; top: Entry[] }

const LEVELS = ['easy', 'normal', 'hard'] as const
type Level = typeof LEVELS[number]

const TEXT: Record<Lang, { title: string; levels: Record<Level, string>; empty: string; players: (n: number) => string }> = {
  en: { title: 'Game leaderboard', levels: { easy: 'Easy', normal: 'Normal', hard: 'Hard' },
    empty: 'No score yet: be the first in the Ghost Hands app.', players: n => `${n} player${n > 1 ? 's' : ''}` },
  fr: { title: 'Classement du jeu', levels: { easy: 'Facile', normal: 'Normal', hard: 'Difficile' },
    empty: 'Aucun score pour l’instant : soyez le premier dans l’app Ghost Hands.', players: n => `${n} joueur${n > 1 ? 's' : ''}` },
  es: { title: 'Clasificación del juego', levels: { easy: 'Fácil', normal: 'Normal', hard: 'Difícil' },
    empty: 'Aún no hay puntuaciones: sé el primero en la app Ghost Hands.', players: n => `${n} jugador${n > 1 ? 'es' : ''}` },
  ru: { title: 'Таблица лидеров', levels: { easy: 'Легко', normal: 'Нормально', hard: 'Сложно' },
    empty: 'Пока нет результатов: станьте первым в приложении Ghost Hands.', players: n => `Игроков: ${n}` },
}

export default function GameBoard({ sheetId }: { sheetId: number }) {
  const t = TEXT[useI18n().lang]
  const [level, setLevel] = useState<Level>('normal')
  const [board, setBoard] = useState<Board | null>(null)

  useEffect(() => {
    let live = true
    setBoard(null)
    call<Board>(`/api/music/app/sheets/${sheetId}/game?level=${level}`).then(b => { if (live) setBoard(b) }, () => {})
    return () => { live = false }
  }, [sheetId, level])

  return (
    <section className="board" aria-labelledby="board-title">
      <div className="board-head">
        <h2 id="board-title">{t.title}</h2>
        {board && board.total > 0 && <span className="muted">{t.players(board.total)}</span>}
      </div>
      <div className="board-levels" role="group" aria-label={t.title}>
        {LEVELS.map(l => <button key={l} type="button" aria-pressed={l === level} onClick={() => setLevel(l)}>{t.levels[l]}</button>)}
      </div>
      {board && (board.top.length === 0 ? <p className="muted">{t.empty}</p> : <ol className="board-list">
        {board.top.map(e => <li key={e.rank}>
          <span className="board-rank">{e.rank}</span>
          <Link to={`/u/${e.handle}`}>@{e.handle}</Link>
          <span className="board-stars" aria-label={`${e.stars}/3`}>{'★'.repeat(e.stars)}</span>
          <b>{e.score.toLocaleString()}</b>
        </li>)}
      </ol>)}
    </section>
  )
}
