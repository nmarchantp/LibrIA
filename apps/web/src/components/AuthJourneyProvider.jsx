import { useEffect, useRef, useState } from 'react'
import { AuthJourneyContext } from '../context/AuthJourneyContext'
import './AuthJourney.css'

// Lives above route guards, so successful authentication cannot cut off the scene.
export default function AuthJourneyProvider({ children }) {
  const [journey, setJourney] = useState(null)
  const [motionEnabled, setMotionEnabled] = useState(true)
  const locked = useRef(false)
  const wait = useRef(null)
  const mounted = useRef(true)
  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false; if (wait.current) { clearTimeout(wait.current.timer); wait.current.resolve() } }
  }, [])
  const run = async (scene, operation, navigate) => {
    if (locked.current) return
    locked.current = true
    setJourney({ scene, phase: 'pending' })
    // Coordinates of the small cat in the existing login landscape (cover crop).
    const imageScale = Math.max(innerWidth / 1774, innerHeight / 887)
    const cat = {
      '--recovery-cat-x': `${(innerWidth - 1774 * imageScale) / 2 + 1774 * imageScale * .115}px`,
      '--recovery-cat-y': `${(innerHeight - 887 * imageScale) / 2 + 887 * imageScale * .605}px`,
    }
    try {
      const result = await operation?.()
      if (result === false) return
      if (!mounted.current) return
      const recovery = scene === 'recovery' || scene === 'recovery-exit'
      if (scene === 'recovery') {
        // Load the artwork before starting the camera, including on first visit.
        await new Promise(resolve => {
          const image = new Image()
          const timer = setTimeout(resolve, 800)
          image.onload = image.onerror = () => { clearTimeout(timer); resolve() }
          image.src = '/images/recovery-universe/guardian-cat-v1.png'
        })
      }
      if (!mounted.current) return
      const reduced = !motionEnabled
      const duration = recovery ? reduced ? 150 : scene === 'recovery-exit' ? 260 : 950 : reduced ? 450 : 1100
      setJourney({ scene, phase: 'playing', reduced, cat })
      await new Promise(resolve => { wait.current = { resolve, timer: setTimeout(resolve, duration) } })
      if (mounted.current) {
        navigate()
        if (recovery) {
          // Keep the scene over the route change, then reveal the painted page.
          setJourney({ scene, phase: 'revealing', reduced, cat })
          await new Promise(resolve => { wait.current = { resolve, timer: setTimeout(resolve, scene === 'recovery-exit' ? 120 : 240) } })
        }
      }
    } finally {
      locked.current = false; wait.current = null
      if (mounted.current) setJourney(null)
    }
  }
  return <AuthJourneyContext.Provider value={{ holding: Boolean(journey), motionEnabled, setMotionEnabled, run }}>
    <div className="auth-journey-content" inert={['playing', 'revealing'].includes(journey?.phase) || undefined} data-auth-journey={journey?.phase || 'idle'}>{children}</div>
    {['playing', 'revealing'].includes(journey?.phase) && <div className="auth-journey" data-scene={journey.scene} data-phase={journey.phase} data-reduced={journey.reduced} style={journey.cat} aria-hidden="true">
      <div className="auth-journey-landscape" /><div className="auth-journey-library" /><div className="auth-journey-light" />
      {journey.scene === 'recovery-exit' && <div className="auth-journey-recovery" />}
    </div>}
  </AuthJourneyContext.Provider>
}
