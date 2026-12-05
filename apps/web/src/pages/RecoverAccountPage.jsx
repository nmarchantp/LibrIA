import { useEffect, useRef, useState } from 'react'
import { ArrowLeft, ArrowRight, BookOpen, Check, Eye, EyeOff, KeyRound, Mail, ShieldCheck, Sparkles } from 'lucide-react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { apiRequest } from '../api/client'
import { useAuthJourney } from '../context/AuthJourneyContext'
import './RecoverAccountPage.css'

export default function RecoverAccountPage() {
  const [params] = useSearchParams()
  const { motionEnabled, setMotionEnabled, run: journey, holding } = useAuthJourney()
  const navigate = useNavigate()
  const [purpose, setPurpose] = useState(params.get('deadline') ? 'recover_deletion' : 'password_reset')
  const [stage, setStage] = useState('request')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [passwordVisible, setPasswordVisible] = useState(false)
  const [delivery, setDelivery] = useState(null)
  const locked = useRef(false)
  const mounted = useRef(true)
  const heading = useRef(null)
  const deadline = params.get('deadline')
  const deletion = purpose === 'recover_deletion'
  const returnToLogin = event => {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
    event.preventDefault()
    if (!locked.current && !holding) journey('recovery-exit', null, () => navigate('/login'))
  }
  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])
  useEffect(() => { heading.current?.focus() }, [stage])
  useEffect(() => {
    if (!delivery) return
    const timer = setTimeout(() => setDelivery(null), 1200)
    return () => clearTimeout(timer)
  }, [delivery])
  const changePurpose = value => {
    if (locked.current) return
    setPurpose(value); setStage('request'); setError(''); setMessage(''); setPasswordVisible(false)
  }
  const submit = async event => {
    event.preventDefault()
    if (locked.current) return
    locked.current = true
    setBusy(true); setError(''); setMessage('')
    const form = event.currentTarget
    const requesting = stage === 'request'
    if (requesting) {
      const button = form.querySelector('.recovery-submit').getBoundingClientRect()
      const left = button.left + button.width / 2
      const top = button.top + button.height / 2
      setDelivery({ left, top, '--delivery-dx': `${innerWidth * .86 - left}px`, '--delivery-dy': `${innerHeight * .74 - top}px` })
    }
    const path = requesting ? `/accounts/recovery/request?purpose=${purpose}`
      : deletion ? '/accounts/recovery/deletion' : '/accounts/recovery/password'
    try {
      const result = await apiRequest(path, { method: 'POST', __sessionRetry: true,
        body: JSON.stringify(Object.fromEntries(new FormData(form))) })
      if (!mounted.current) return
      form.reset()
      setMessage(requesting ? 'Si la cuenta es elegible, recibirás un correo con instrucciones.'
        : result?.suspended ? 'Eliminación cancelada. La suspensión administrativa continúa vigente; contacta al administrador.'
          : deletion ? 'Eliminación cancelada. Ya puedes ingresar.' : 'Contraseña restablecida. Ya puedes ingresar.')
      setStage(requesting ? 'verify' : 'complete')
      setPasswordVisible(false)
    } catch (cause) { if (mounted.current) { setError(cause.message); setDelivery(null) } }
    finally { locked.current = false; if (mounted.current) setBusy(false) }
  }

  return <main className="auth-page recovery-page" data-motion={motionEnabled ? 'enabled' : 'disabled'} data-stage={stage} data-sending={busy || undefined}>
    <div className="recovery-landscape" aria-hidden="true" /><div className="recovery-shade" aria-hidden="true" />
    <div className="recovery-cat-magic" aria-hidden="true"><Sparkles /><i /><i /><i /></div>
    {delivery && <span className="recovery-delivery" style={delivery} aria-hidden="true"><Mail size={23} /></span>}
    <Link className="recovery-brand" to="/login" onClick={returnToLogin} aria-disabled={busy || holding}><BookOpen size={23} aria-hidden="true" /><span>LibrIAverse<small>Tu universo literario</small></span></Link>
    <section className="auth-card recovery-card" aria-labelledby="recovery-heading">
      <div className="recovery-emblem" aria-hidden="true">{stage === 'complete' ? <Check /> : <KeyRound />}<Sparkles /></div>
      <span className="recovery-eyebrow">Tu historia continúa aquí</span>
      <h1 id="recovery-heading" ref={heading} tabIndex={-1}>{stage === 'complete' ? 'Un nuevo capítulo' : stage === 'verify' ? 'La llave está en tu correo' : 'Recuperar acceso'}</h1>
      <p className="recovery-intro">{stage === 'complete' ? 'Tu solicitud fue confirmada.' : stage === 'verify' ? 'Trae el código que recibiste. Tu universo literario te está esperando.' : 'A veces solo hace falta una pequeña llave para volver a tu universo.'}</p>
      {stage !== 'complete' && <>
        <div className="recovery-purposes" role="group" aria-label="Operación de recuperación">
          <button type="button" disabled={busy} aria-pressed={!deletion} onClick={() => changePurpose('password_reset')}><KeyRound size={16} aria-hidden="true" />Contraseña</button>
          <button type="button" disabled={busy} aria-pressed={deletion} onClick={() => changePurpose('recover_deletion')}><ShieldCheck size={16} aria-hidden="true" />Conservar mi cuenta</button>
        </div>
        <p className="recovery-purpose-hint">{deletion ? 'Cancelar una eliminación de cuenta pendiente.' : 'Crear una nueva contraseña para tu cuenta.'}</p>
        <ol className="recovery-steps" aria-label="Pasos de recuperación"><li aria-current={stage === 'request' ? 'step' : undefined}><span>{stage === 'verify' ? <Check size={12} /> : '1'}</span>Solicitar código</li><li aria-current={stage === 'verify' ? 'step' : undefined}><span>2</span>Recuperar acceso</li></ol>
      </>}
      {deadline && !Number.isNaN(Date.parse(deadline)) && deletion && stage !== 'complete' && <p className="recovery-deadline">Puedes cancelar la eliminación hasta el {new Date(deadline).toLocaleString('es-CL', { timeZone: 'America/Santiago' })}. Al cumplirse ese instante termina el plazo de recuperación.</p>}
      {message && <p className="recovery-notice" role="status">{message}</p>}
      {error && <p className="recovery-error" role="alert">{error}</p>}
      {stage !== 'complete' && <form key={`${purpose}-${stage}`} onSubmit={submit} aria-label={stage === 'request' ? 'Solicitar código de recuperación' : 'Confirmar recuperación'}>
        <fieldset disabled={busy}>
          {stage === 'request' ? <label htmlFor="recovery-email">Correo de la cuenta<div className="recovery-input"><Mail size={17} aria-hidden="true" /><input id="recovery-email" name="email" type="email" placeholder="tu@correo.cl" autoComplete="email" required /></div></label> : <>
            <label htmlFor="recovery-token">Código recibido por correo<div className="recovery-input"><KeyRound size={17} aria-hidden="true" /><input id="recovery-token" name="token" placeholder="Pega aquí tu código completo" autoComplete="off" autoCapitalize="none" spellCheck={false} minLength={32} maxLength={128} required /></div></label>
            {!deletion && <label htmlFor="recovery-password">Nueva contraseña<div className="recovery-input recovery-password"><KeyRound size={17} aria-hidden="true" /><input id="recovery-password" name="new_password" type={passwordVisible ? 'text' : 'password'} autoComplete="new-password" minLength={8} maxLength={128} required aria-describedby="recovery-password-hint" /><button type="button" aria-label={passwordVisible ? 'Ocultar contraseña' : 'Mostrar contraseña'} aria-pressed={passwordVisible} onClick={() => setPasswordVisible(value => !value)}>{passwordVisible ? <EyeOff size={18} /> : <Eye size={18} />}</button></div><small id="recovery-password-hint">Entre 8 y 128 caracteres.</small></label>}
          </>}
          <button className="button primary recovery-submit" aria-busy={busy}>{busy ? 'Preparando tu llave…' : stage === 'request' ? 'Enviar código' : deletion ? 'Cancelar eliminación' : 'Restablecer contraseña'}{!busy && <ArrowRight size={17} aria-hidden="true" />}</button>
        </fieldset>
      </form>}
      {stage !== 'complete' && <>
        <p className="recovery-security"><ShieldCheck size={15} aria-hidden="true" />El código vence en 10 minutos y se utiliza una sola vez.</p>
        {deletion && <p className="recovery-security-note">Cancelar la eliminación no levanta suspensiones administrativas.</p>}
        <button className="recovery-text-button" type="button" disabled={busy} onClick={() => { setStage(stage === 'request' ? 'verify' : 'request'); setMessage(''); setError(''); setPasswordVisible(false) }}>{stage === 'request' ? 'Ya tengo un código' : 'Solicitar otro código'}</button>
      </>}
      <Link className={`recovery-back${stage === 'complete' ? ' recovery-back--complete' : ''}`} to="/login" onClick={returnToLogin} aria-disabled={busy || holding}><ArrowLeft size={16} aria-hidden="true" />{stage === 'complete' ? 'Volver a iniciar sesión' : 'Volver al acceso'}</Link>
    </section>
    <p className="recovery-scene-caption" aria-hidden="true">Siempre hay un camino de vuelta<br /><span>a las historias que te esperan.</span></p>
    <button className="recovery-motion-toggle" type="button" aria-pressed={motionEnabled} onClick={() => setMotionEnabled(value => !value)}>{motionEnabled ? 'Pausar animaciones' : 'Activar animaciones'}</button>
  </main>
}
