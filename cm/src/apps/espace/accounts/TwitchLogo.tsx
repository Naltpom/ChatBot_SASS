// Logo de Twitch : réseau hors du registre des plateformes de publication (Clip Maker le lit, il ne publie rien).
export function TwitchLogo({ size = 16 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" className="plogo plogo-twitch" aria-hidden="true">
      <rect width="24" height="24" rx="5" fill="#9146ff" />
      <path fill="#fff" d="M7.2 4.5 5.5 8v10h3.6v2h2l2-2h2.9l4.5-4.5v-9zm10.8 8.4-2.1 2.1h-3.3l-2 2v-2H7.7V6.2H18z" />
      <path fill="#fff" d="M11.1 8.5h1.6v4h-1.6zm4 0h1.6v4h-1.6z" />
    </svg>
  )
}
