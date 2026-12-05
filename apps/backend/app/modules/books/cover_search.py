"""Administrator cover discovery. Only cover metadata is changed; no AI calls."""
import hashlib
import re
import uuid
from urllib.parse import urlsplit, urlunsplit

from fastapi import HTTPException
from sqlalchemy import func, select, text

from app.modules.books.evidence import BibliographicDataError, normalize_isbns
from app.modules.books.google_books import google_request, safe_volume_info, valid_volume
from app.modules.books.identity import bibliographic_title, identity_matches
from app.modules.books.models import Author, CatalogSource, Edition, EditionCover, Work, WorkAuthor
from app.modules.books.policy import execute_catalog_command, provider_budget
from app.modules.books import open_library


def missing_clause():
    return (func.trim(func.coalesce(Edition.cover_url, '')) == '') & ~select(EditionCover.edition_id).where(
        EditionCover.edition_id == Edition.id).exists()


def edition_context(db, edition_id):
    edition = db.get(Edition, edition_id, populate_existing=True)
    if not edition:
        raise HTTPException(404, 'Edición no encontrada')
    work = db.get(Work, edition.work_id)
    authors = list(db.scalars(select(Author.name).join(WorkAuthor, WorkAuthor.author_id == Author.id)
                              .where(WorkAuthor.work_id == work.id).order_by(WorkAuthor.position)))
    return {'edition_id': str(edition.id), 'work_id': str(work.id), 'title': edition.title,
            'work_title': work.title, 'authors': authors, 'isbn': edition.isbn13 or edition.isbn10,
            'language': edition.language, 'publisher': edition.publisher_name,
            'published_date': edition.publication_date}


def missing_editions(db, offset=0, limit=20):
    total = db.scalar(select(func.count()).select_from(Edition).where(missing_clause()))
    ids = list(db.scalars(select(Edition.id).where(missing_clause()).order_by(Edition.title, Edition.id)
                          .offset(offset).limit(limit)))
    editionless = db.scalar(select(func.count()).select_from(Work).where(
        ~select(Edition.id).where(Edition.work_id == Work.id).exists()))
    return {'items': [edition_context(db, key) for key in ids], 'total': total,
            'without_editions': editionless, 'offset': offset, 'limit': limit}


def image_url(info, provider='google-books'):
    for key in ('thumbnail', 'smallThumbnail'):
        value = info['imageLinks'].get(key)
        if not value:
            continue
        parts = urlsplit(value)
        if (parts.scheme in {'http', 'https'} and not parts.username and not parts.password
                and parts.hostname in ({'covers.openlibrary.org'} if provider == 'open-library'
                                       else {'books.google.com', 'books.googleusercontent.com'})
                and parts.port in {None, 80, 443}):
            if provider == 'open-library' and not re.fullmatch(r'/b/id/[1-9][0-9]*-[SML]\.jpg', parts.path):
                continue
            return urlunsplit(('https', parts.netloc, parts.path, parts.query, ''))
    return None


def candidate_for(item, context, provider='google-books'):
    if not valid_volume(item):
        return None
    if provider == 'open-library':
        external_id = open_library.key((item.get('openLibrary') or {}).get('editionKey'), 'M')
        if not external_id or item['id'] != 'openlibrary:' + external_id:
            return None
    elif provider == 'google-books' and re.fullmatch(r'[A-Za-z0-9_-]{1,200}', item['id']):
        external_id = item['id']
    else:
        return None
    info = safe_volume_info(item)
    try:
        url = image_url(info, provider)
        ten, thirteen = normalize_isbns([value.get('identifier', '') for value in info['industryIdentifiers']
                                       if value.get('type') in {'ISBN_10', 'ISBN_13'}])
    except (BibliographicDataError, ValueError):
        return None
    if not url:
        return None
    language = info.get('language')
    if context['language'] and (not language or context['language'].split('-')[0].casefold() != language.split('-')[0].casefold()):
        return None
    isbn_match = False
    if context['isbn']:
        try:
            _, local = normalize_isbns([context['isbn']])
        except BibliographicDataError:
            return None
        if local != thirteen:
            return None  # Another ISBN is another edition, even with the same title.
        isbn_match = True
    else:
        if not identity_matches(context['title'], context['authors'], bibliographic_title(info), info['authors']):
            return None
    # ISBN matches are automatic; title/author matches require visual review.
    return {'volume_id': external_id, 'provider': provider, 'title': bibliographic_title(info), 'authors': info['authors'],
            'isbn': thirteen or ten, 'language': language, 'publisher': info.get('publisher'),
            'published_date': info.get('publishedDate'), 'cover_url': url,
            'match': 'isbn' if isbn_match else 'title_author'}


def discover(context):
    if context['isbn']:
        query = 'isbn:' + context['isbn']
    elif context['authors']:
        title = context['title'].replace('"', '')
        author = context['authors'][0].replace('"', '')
        query = f'intitle:"{title}" inauthor:"{author}"'
    else:
        return []
    with provider_budget():
        response = google_request(query=query, language=context['language'] or None)
    if response.get('partial'):
        raise HTTPException(502, response.get('warning') or 'Google Books devolvió una búsqueda incompleta.')
    candidates = [value for item in response.get('items', []) if (value := candidate_for(item, context))]
    if candidates:
        return list({item['volume_id']: item for item in candidates}.values())[:12]
    with provider_budget():
        fallback = open_library.search(context['isbn'] or context['title'],
                                       'isbn' if context['isbn'] else 'title')
    candidates = [value for item in fallback.get('items', [])
                  if (value := candidate_for(item, context, 'open-library'))]
    return list({item['volume_id']: item for item in candidates}.values())[:12]


def search_edition(db, edition_id):
    context = edition_context(db, edition_id)
    db.rollback()  # Never hold row locks during provider I/O.
    return {'edition': context, 'items': discover(context)}


def remember(db, edition_id, status, volume_id=None, provider='google-books'):
    db.execute(text("""INSERT INTO app.catalog_cover_lookups
        (edition_id,status,attempts,last_attempt_at,next_attempt_at,provider,external_id)
        VALUES (:id,:status,1,now(),now()+interval '7 days',:provider,:volume)
        ON CONFLICT(edition_id) DO UPDATE SET status=EXCLUDED.status,
        attempts=app.catalog_cover_lookups.attempts+1,last_attempt_at=now(),
        next_attempt_at=EXCLUDED.next_attempt_at,provider=EXCLUDED.provider,external_id=EXCLUDED.external_id"""),
        {'id': edition_id, 'status': status, 'volume': volume_id, 'provider': provider})


def save_cover(db, actor, edition_id, item, provider='google-books'):
    from app.modules.books.canonical import lock_catalog_writes, identity_snapshot
    from app.modules.books.catalog_models import CatalogOperation, CatalogOperationEffect
    from app.modules.books.maintenance import require_maintenance, row_image, editorial_source
    require_maintenance(db, actor)
    lock_catalog_writes(db)
    edition = db.scalar(select(Edition).where(Edition.id == edition_id).with_for_update().execution_options(populate_existing=True))
    if not edition:
        raise HTTPException(404, 'Edición no encontrada')
    if (edition.cover_url or '').strip() or db.get(EditionCover, edition_id):
        return {'status': 'already_has_cover', 'edition_id': str(edition_id)}
    context = edition_context(db, edition_id)
    candidate = candidate_for(item, context, provider)  # Revalidate against the current catalog under lock.
    if not candidate:
        raise HTTPException(409, 'La portada ya no coincide con los datos actuales de esta edición.')
    old = row_image(edition)
    edition.cover_url = candidate['cover_url']
    prior_source = db.scalar(select(CatalogSource).where(CatalogSource.edition_id == edition.id,
                                                       CatalogSource.provider == 'libria-editorial'))
    old_source = row_image(prior_source) if prior_source else None
    source = editorial_source(db, edition, context['authors'])
    db.flush()
    root = identity_snapshot(db).root(edition.work_id)
    operation = CatalogOperation(actor_user_id=actor, operation_type='admin_import', request_key=str(uuid.uuid4()),
        request_hash=hashlib.sha256((str(edition_id) + provider + candidate['volume_id']).encode()).hexdigest(),
        target_work_id=root, reason='Completar portada desde ' + ('Open Library' if provider == 'open-library' else 'Google Books'),
        evidence={'provider': provider, 'volume_id': candidate['volume_id'], 'match': candidate['match']},
        context={'action': 'edition_cover', 'cover_url': candidate['cover_url'], 'edition_id': str(edition_id)})
    db.add(operation)
    db.flush()
    db.add(CatalogOperationEffect(operation_id=operation.id, ordinal=1, entity_table='app.ediciones',
                                 entity_id=edition.id, before_state=old, after_state=row_image(edition)))
    db.add(CatalogOperationEffect(operation_id=operation.id, ordinal=2, entity_table='app.fuentes_catalogo',
                                 entity_id=source.id, before_state=old_source, after_state=row_image(source)))
    remember(db, edition_id, 'completed', candidate['volume_id'], provider)
    db.execute(text('INSERT INTO analytics.dirty_catalog(work_id) VALUES (:id) ON CONFLICT DO NOTHING'), {'id': root})
    return {'status': 'saved', 'edition_id': str(edition_id), 'cover_url': edition.cover_url}


def apply_cover(db, actor, edition_id, volume_id, provider='google-books'):
    # Use provider detail, never a cover URL supplied by a browser.
    db.rollback()
    with provider_budget():
        if provider == 'open-library' and open_library.key(volume_id, 'M'):
            item = open_library.detail(volume_id)
        elif provider == 'google-books' and re.fullmatch(r'[A-Za-z0-9_-]{1,200}', volume_id):
            item = google_request('/' + volume_id)
        else:
            raise HTTPException(422, 'Referencia de portada inválida')
    return execute_catalog_command(db, lambda: save_cover(db, actor, edition_id, item, provider))


def scan_next(db, actor):
    # A short request per edition lets the browser stop and resume without losing saved covers.
    edition_id = db.scalar(select(Edition.id).where(missing_clause(), ~select(text('1')).select_from(
        text('app.catalog_cover_lookups l')).where(text("""l.edition_id=app.ediciones.id AND l.next_attempt_at>now()
            AND (l.status='completed' OR l.provider='google-books+open-library')""")).exists())
        .order_by(Edition.id).limit(1))
    if edition_id is None:
        return {'status': 'finished'}
    context = edition_context(db, edition_id)
    db.rollback()
    candidates = discover(context)
    exact = [item for item in candidates if item['match'] == 'isbn']
    if len(exact) == 1:
        result = apply_cover(db, actor, edition_id, exact[0]['volume_id'], exact[0].get('provider', 'google-books'))
    else:
        def record():
            from app.modules.books.maintenance import require_maintenance
            require_maintenance(db, actor)
            remember(db, edition_id, 'not_found', provider='google-books+open-library')
        execute_catalog_command(db, record)
        result = {'status': 'review' if candidates else 'not_found'}
    return {**result, 'title': context['title'], 'edition_id': str(edition_id)}
