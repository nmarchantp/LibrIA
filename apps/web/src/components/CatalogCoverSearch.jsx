import { useEffect, useRef, useState } from 'react'
import { BookOpen, Search, Square, RefreshCw } from 'lucide-react'
import { adminCatalogRequest, catalogChanged } from '../services/adminCatalogService'

export default function CatalogCoverSearch({ canEdit, onSaved }) {
  const [data, setData] = useState(null)
  const [offset, setOffset] = useState(0)
  const [revision, setRevision] = useState(0)
  const [loading, setLoading] = useState(false)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [results, setResults] = useState(null)
  const [scanning, setScanning] = useState(false)
  const [progress, setProgress] = useState({ checked: 0, saved: 0, review: 0 })
  const stop = useRef(false)
  const alive = useRef(true)
  useEffect(() => {
    alive.current = true
    return () => { alive.current = false; stop.current = true }
  }, [])
  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    adminCatalogRequest(`/covers/missing?offset=${offset}&limit=20`, { signal: controller.signal })
      .then(value => {
        setData(value)
        if (!value.items.length && offset > 0) setOffset(Math.max(0, offset - 20))
      }).catch(cause => { if (cause.name !== 'AbortError') setError(cause.message) })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [offset, revision])
  const refresh = () => { setRevision(value => value + 1); onSaved(); catalogChanged() }
  async function search(edition) {
    setBusy(edition.edition_id); setError(''); setMessage(''); setResults(null)
    try {
      const value = await adminCatalogRequest(`/covers/${edition.edition_id}/search`, { body: {} })
      if (alive.current) setResults(value)
    } catch (cause) { if (alive.current) setError(cause.message) }
    finally { if (alive.current) setBusy('') }
  }
  async function apply(candidate) {
    setBusy(candidate.volume_id); setError(''); setMessage('')
    try {
      const value = await adminCatalogRequest(`/covers/${results.edition.edition_id}/apply`, { body: { volume_id: candidate.volume_id, provider: candidate.provider || 'google-books' } })
      if (!alive.current) return
      setMessage(value.status === 'saved' ? 'Portada guardada en LibrIAverse.' : 'La edición ya tiene una portada; se conservó la existente.')
      setResults(null); refresh()
    } catch (cause) { if (alive.current) setError(cause.message) }
    finally { if (alive.current) setBusy('') }
  }
  async function scan() {
    stop.current = false
    setScanning(true); setError(''); setMessage(''); setResults(null)
    setProgress({ checked: 0, saved: 0, review: 0 })
    try {
      while (!stop.current && alive.current) {
        const value = await adminCatalogRequest('/covers/scan-next', { body: {} })
        if (!alive.current) break
        if (value.status === 'finished') {
          setMessage('Búsqueda terminada. Las ediciones sin coincidencia segura siguen disponibles para revisión manual.'); break
        }
        setProgress(current => ({ checked: current.checked + 1,
          saved: current.saved + Number(value.status === 'saved'),
          review: current.review + Number(['review', 'not_found'].includes(value.status)) }))
        setMessage(`Última edición revisada: ${value.title}`)
        setRevision(current => current + 1)
      }
      if (alive.current && stop.current) setMessage('Búsqueda detenida. Las portadas guardadas se conservan.')
    } catch (cause) { if (alive.current) setError(cause.message) }
    finally {
      if (alive.current) { setScanning(false); refresh() }
    }
  }
  const disabled = Boolean(busy) || scanning
  return <section className="catalog-panel catalog-cover-search" aria-label="Búsqueda de portadas">
    <div className="catalog-section-title"><div><h2>Portadas de Google Books y Open Library</h2>
      <p>Busca primero en Google Books y, si no encuentra una portada compatible, en Open Library. La búsqueda automática guarda solo una coincidencia única por ISBN e idioma. Las demás se revisan antes de guardar.</p></div>
      <button type="button" disabled={disabled || loading} onClick={() => setRevision(value => value + 1)}><RefreshCw size={16} />Actualizar</button></div>
    <p>{data ? `${data.total} ediciones sin portada.` : 'Cargando ediciones…'}</p>
    {!!data?.without_editions && <p className="catalog-help">Hay {data.without_editions} obras sin ediciones. Añade sus datos desde Libros y ediciones para poder asignarles una portada.</p>}
    <div className="catalog-cover-actions">
      {scanning ? <button type="button" onClick={() => { stop.current = true }}><Square size={16} />Detener al terminar esta edición</button>
        : canEdit && <button type="button" className="catalog-primary" disabled={disabled || !data?.total} onClick={scan}><Search size={16} />Buscar y completar por ISBN</button>}
      <small>El recorrido continúa mientras esta pestaña esté abierta. Los resultados sin coincidencia automática se omiten durante siete días; puedes buscarlos manualmente en cualquier momento.</small>
    </div>
    {!!progress.checked && <p role="status">Revisadas: {progress.checked} · Guardadas: {progress.saved} · Sin coincidencia automática: {progress.review}</p>}
    {scanning && <p role="status">Buscando en Google Books y, si hace falta, en Open Library…</p>}
    {error && <p role="alert" className="catalog-error">{error}</p>}
    {message && <p role="status" className="catalog-success">{message}</p>}
    {results && <section className="catalog-cover-results" aria-label="Portadas encontradas">
      <div className="catalog-section-title"><div><h3>Elegir portada para {results.edition.title}</h3><p>{results.edition.authors.join(', ')} · ISBN: {results.edition.isbn || 'Sin registrar'}</p></div>
        <button type="button" disabled={disabled} onClick={() => setResults(null)}>Cerrar resultados</button></div>
      {!results.items.length && <p>No encontramos una portada compatible con los datos de esta edición. Revisa su título, autores, ISBN e idioma desde Gestionar.</p>}
      <div className="catalog-cover-grid">{results.items.map(item => <article key={item.volume_id}>
        <img src={item.cover_url} alt={`Portada de ${item.title}`} loading="lazy" referrerPolicy="no-referrer" />
        <div><h4>{item.title}</h4><p>{item.authors.join(', ')}</p><p>{[item.publisher, item.published_date, item.language].filter(Boolean).join(' · ')}</p>
          <p>ISBN: {item.isbn || 'No disponible'}</p><small>{item.match === 'isbn' ? 'Coincide el ISBN' : 'Coinciden título y autores; revisa la edición'}</small>
          <a href={item.provider === 'open-library' ? `https://openlibrary.org/books/${encodeURIComponent(item.volume_id)}` : `https://books.google.com/books?id=${encodeURIComponent(item.volume_id)}`} target="_blank" rel="noreferrer">Ver en {item.provider === 'open-library' ? 'Open Library' : 'Google Books'}</a>
          {canEdit && <button type="button" className="catalog-primary" disabled={disabled} onClick={() => apply(item)}>{busy === item.volume_id ? 'Guardando…' : 'Usar esta portada'}</button>}</div>
      </article>)}</div>
    </section>}
    <div className="catalog-table-wrap"><table className="catalog-cover-table"><thead><tr><th>Edición sin portada</th><th>ISBN</th><th>Acción</th></tr></thead>
      <tbody>{data?.items.map(item => <tr key={item.edition_id}><td><strong><BookOpen size={15} /> {item.title}</strong><small>{item.authors.join(', ') || 'Autor por completar'} · {item.language}</small></td>
        <td>{item.isbn || 'Sin ISBN'}</td><td><button type="button" disabled={disabled || !canEdit} onClick={() => search(item)}><Search size={15} />{busy === item.edition_id ? 'Buscando…' : 'Buscar portada'}</button></td></tr>)}</tbody></table></div>
    {!loading && data?.total === 0 && <p>Todas las ediciones registradas tienen portada.</p>}
    <footer className="catalog-pagination"><span>{data?.total ? `${offset + 1}–${Math.min(offset + 20, data.total)} de ${data.total}` : '0 pendientes'}</span>
      <div><button type="button" disabled={disabled || loading || offset === 0} onClick={() => setOffset(value => Math.max(0, value - 20))}>Anterior</button>
        <button type="button" disabled={disabled || loading || offset + 20 >= (data?.total || 0)} onClick={() => setOffset(value => value + 20)}>Siguiente</button></div></footer>
  </section>
}
