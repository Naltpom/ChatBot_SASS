// Grille d'une composition de l'app (temps à l'horizontale), pour l'admin et la page partagée.
import type { Grid } from '../drumSynth'

// Batterie : ordre d'affichage des pistes (haut en bas), les valeurs sont les numéros de piste de l'app.
const ROWS = [2, 7, 1, 4, 5, 3, 6, 8, 0]

export interface GridShape extends Grid { bars: number; beats_per_bar: number }

export function GrooveGrid({ g, label }: { g: GridShape; label: string }) {
  const steps = g.bars * g.beats_per_bar * g.steps_per_beat
  const perBar = g.beats_per_bar * g.steps_per_beat
  const pitched = !!g.instrument && g.instrument !== 'batterie'
  const lanes = pitched ? g.notes.map(n => n[1]) : []
  const top = pitched ? Math.max(...lanes, 60) : 0
  const rows = pitched ? top - Math.min(...lanes, 60) + 1 : ROWS.length
  const y = (lane: number) => (pitched ? top - lane : ROWS.indexOf(lane))
  const foot = (lane: number) => (pitched ? lane < 60 : lane === 8 || lane === 0)
  return (
    <div className="groove-grid">
      <svg viewBox={`0 0 ${steps * 4} ${rows * 4}`} width="100%" height={Math.min(rows, 24) * 12}
        style={{ minWidth: steps * 6 }} preserveAspectRatio="none" role="img" aria-label={label}>
        {Array.from({ length: g.bars }, (_, b) => (
          <rect key={b} x={b * perBar * 4} y={0} width={0.4} height={rows * 4} className="bar" />
        ))}
        {g.notes.map(([step, lane, vel]) => (
          <rect key={`${step}-${lane}`} x={step * 4 + 0.5} y={y(lane) * 4 + 0.5} width={3} height={3} rx={0.8}
            className={foot(lane) ? 'foot' : 'hand'} opacity={0.35 + (vel / 127) * 0.65} />
        ))}
      </svg>
    </div>
  )
}
