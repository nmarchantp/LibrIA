import { Sparkles } from 'lucide-react'

// Internal evidence keys (e.g. "review:<uuid>:1") that the model sometimes copies into its prose.
const KEY = String.raw`[a-z_]+:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(?::\d+)?`
const KEY_RUN = new RegExp(String.raw`${KEY}(?:\s*(?:,|\by\b|\be\b)\s*${KEY})*`, 'gi')
const KEY_ONE = new RegExp(KEY, 'gi')
// Lead-ins that only make sense when followed by a reference.
const DANGLING = /[,;]?\s*(?:según (?:se )?(?:observa|ve|aprecia|refleja|muestra)n? en|según|respaldad[oa]s? por|evidenciad[oa]s? (?:en|por)|reflejad[oa]s? en|como se (?:ve|observa|aprecia) en|como (?:muestran?|indican?)|presentes? en|en)\s*$/i

const shortTitle = title => title.split('/')[0].replace(/\s*\([^)]*\)/g, '').split(':')[0].trim()

// Splits a paragraph into text and book segments, replacing evidence keys with
// the titles they point to, or dropping them (and their lead-in) when unknown.
function readableSegments(paragraph, titles) {
  const segments = []
  let last = 0
  for (const match of paragraph.matchAll(KEY_RUN)) {
    let before = paragraph.slice(last, match.index)
    const books = [...new Set(match[0].match(KEY_ONE).map(key => titles.get(key)).filter(Boolean))]
    if (books.length) {
      segments.push({ text: before })
      books.forEach((book, index) => {
        if (index) segments.push({ text: index === books.length - 1 ? ' y ' : ', ' })
        segments.push({ book })
      })
    } else {
      before = before.replace(DANGLING, '')
      segments.push({ text: before })
    }
    last = match.index + match[0].length
  }
  segments.push({ text: paragraph.slice(last) })
  // Tidy spacing left behind by removed references.
  return segments.map(segment => segment.text === undefined ? segment
    : { text: segment.text.replace(/\s+([,.;:])/g, '$1').replace(/,\s*,/g, ',').replace(/\s{2,}/g, ' ') })
}

export default function ReaderEssence({ essence, evidence = [] }) {
  const titles = new Map(evidence.filter(item => item.book_title).map(item => [item.source_key.toLowerCase(), shortTitle(item.book_title)]))
  const lookup = { get: key => titles.get(key.toLowerCase()) }
  return <section className="dna-card dna-essence" aria-label="Tu esencia como lector">
    <header className="dna-card-heading"><div><span className="dna-kicker"><Sparkles size={15} aria-hidden="true" />Tu esencia como lector</span>
      <h3>{essence?.archetype || (essence?.evidence_level === 'partial' ? 'Tus primeras tendencias literarias' : 'Una identidad que se está construyendo')}</h3></div></header>
    {!essence ? <p className="dna-muted">Este análisis es de una versión anterior. Tu esencia podrá incorporarse en una próxima actualización, sin perder las dimensiones ya guardadas.</p>
      : essence.evidence_level === 'insufficient' ? <p className="dna-muted">Todavía faltan reflexiones personales para interpretar tu esencia con suficiente respaldo. Comparte qué disfrutaste, qué te incomodó y por qué en tus reseñas y notas de lectura.</p>
        : <><span className="dna-badge">{essence.evidence_level === 'partial' ? 'Tendencias preliminares' : 'Basado en tus experiencias de lectura'}</span>
          <div className="dna-essence-narrative">{essence.summary?.split(/\n\s*\n/).filter(Boolean).map((paragraph, index) => <p key={index}>
            {readableSegments(paragraph, lookup).map((segment, part) => segment.book
              ? <cite key={part} className="dna-essence-book">{segment.book}</cite> : segment.text)}
          </p>)}</div>
          {essence.traits?.length > 0 && <ul className="dna-tags" aria-label="Rasgos literarios">{essence.traits.map(trait => <li key={trait}>{trait}</li>)}</ul>}</>}
  </section>
}
