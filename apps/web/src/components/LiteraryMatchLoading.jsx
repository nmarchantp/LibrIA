import { useEffect, useId, useRef, useState } from 'react'
import { BookOpen, Sparkles } from 'lucide-react'
import './LiteraryMatchLoading.css'

const messages = [
  'Estamos buscando tu match de libros…',
  'Tu cuestionario es el mapa de esta aventura…',
  'Entre páginas y constelaciones, tu próxima historia te espera…',
  'Buscamos historias que conecten con tu universo…',
  'Un poco de magia para descubrir tu próxima lectura…',
]

export default function LiteraryMatchLoading({ motionEnabled = true, focusOnMount = false, startedAt }) {
  const [message, setMessage] = useState(0)
  const clock = useRef(startedAt || Date.now())
  const [elapsed, setElapsed] = useState(() => Math.max(0, Date.now() - clock.current))
  const gradientId = `match-ring-${useId().replaceAll(':', '')}`
  // An estimated waiting indicator: it never claims completion before results.
  const progress = .08 + .84 * (1 - Math.exp(-elapsed / 35000))
  const heading = useRef(null)
  useEffect(() => {
    const timer = setInterval(() => setElapsed(Math.max(0, Date.now() - clock.current)), 1000)
    return () => clearInterval(timer)
  }, [])
  useEffect(() => {
    if (focusOnMount) heading.current?.focus()
    const timer = setInterval(() => setMessage(current => (current + 1) % messages.length), 6500)
    return () => clearInterval(timer)
  }, [focusOnMount])

  return <section className={`literary-match-loading${motionEnabled ? '' : ' literary-match-loading--still'}`} aria-label="Preparando tus recomendaciones">
    <div className="literary-match-loading-art" role="progressbar" aria-label="Preparando tus recomendaciones" aria-valuetext="Buscando libros afines a tu cuestionario" style={{ '--match-progress-angle': `${progress * 360}deg` }}>
      <span className="literary-match-loading-aura" aria-hidden="true" />
      <svg className="literary-match-loading-ring" viewBox="0 0 180 180" aria-hidden="true">
        <defs><linearGradient id={gradientId} x1="0" y1="1" x2="1" y2="0">
          <stop stopColor="var(--accent-text)" /><stop offset="1" stopColor="var(--primary)" />
        </linearGradient></defs>
        <circle className="literary-match-loading-ring-track" cx="90" cy="90" r="78" />
        <circle className="literary-match-loading-ring-progress" cx="90" cy="90" r="78" pathLength="100" stroke={`url(#${gradientId})`} strokeDasharray="100" strokeDashoffset={100 * (1 - progress)} />
      </svg>
      <span className="literary-match-loading-comet" aria-hidden="true"><i /></span>
      <span className="literary-match-loading-stardust" aria-hidden="true"><i /><i /><i /></span>
      <Sparkles className="literary-match-loading-spark literary-match-loading-spark--one" />
      <BookOpen className="literary-match-loading-book" strokeWidth={1.3} />
      <Sparkles className="literary-match-loading-spark literary-match-loading-spark--two" />
    </div>
    <span className="literary-match-loading-eyebrow">Un nuevo capítulo está por comenzar</span>
    <h2 ref={heading} tabIndex={-1}>Tu universo literario está tomando forma</h2>
    <p className="literary-match-loading-message" role="status" aria-live="polite" aria-atomic="true"><span key={message}>{messages[message]}</span></p>
    <p>Estamos analizando tu cuestionario y preparando recomendaciones de libros en español para ti.</p>
    <p className="literary-match-loading-note">Esto puede tomar unos minutos. La aventura continúa en cuanto tus recomendaciones estén listas.</p>
    <span className="literary-match-loading-dots" aria-hidden="true"><i /><i /><i /></span>
  </section>
}
