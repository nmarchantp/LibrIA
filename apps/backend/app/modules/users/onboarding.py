"""Declared preferences, separate from observed reading evidence and its delays."""
import uuid
import logging
import time
from datetime import datetime, timezone
from typing import Literal, get_args

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator, create_model
from sqlalchemy import delete, select, text

from app.core.config import get_settings
from app.modules.analytics.gemini_context import content_hash
from app.modules.books.models import Work
from app.modules.users.models import User
from app.modules.users.preference_schemas import Identifier
from app.modules.users.preference_models import FavoriteGenre, FavoriteTrope, Genre, Trope, OnboardingFavorite
from app.modules.users.onboarding_recommendations import CATALOG_VERSION, rank_external_candidates, search_queries, validate_selection, RECOMMENDATION_SYSTEM

Emotion = Literal['Ternura', 'Intriga', 'Adrenalina', 'Asombro', 'Nostalgia', 'Inspiración',
                  'Alegría', 'Esperanza', 'Melancolía', 'Suspenso', 'Miedo', 'Sorpresa',
                  'Pasión', 'Empatía', 'Serenidad', 'Diversión', 'Conmoción', 'Euforia']
EMOTIONS = list(get_args(Emotion))
HABITS = ['Estoy comenzando', 'Estoy retomando la lectura', 'Leo ocasionalmente', 'Leo frecuentemente', 'Leo de manera intensiva']
PROMPT_VERSION = 'onboarding-v1'
LOGGER = logging.getLogger(__name__)
GENRE_ALIASES = {
    'fantasia': ['fantasy'], 'ciencia ficcion': ['science fiction'], 'misterio': ['mystery'],
    'terror': ['horror'], 'aventura': ['adventure'], 'poesia': ['poetry'],
    'ficcion historica': ['historical fiction'], 'romance historico': ['historical romance'],
    'romantasia': ['romantasy'], 'biografia': ['biography'], 'thriller': ['suspense'],
}


class GoogleFavorite(BaseModel):
    model_config = ConfigDict(extra='forbid')
    volume_id: str = Field(pattern=r'^[A-Za-z0-9_-]{1,200}$')
    title: str = Field(min_length=1, max_length=1000)
    authors: list[str] = Field(default_factory=list, max_length=100)
    cover_url: str | None = Field(default=None, max_length=2000)


class Answers(BaseModel):
    model_config = ConfigDict(extra='forbid')
    genre_ids: list[Identifier] = Field(default_factory=list, max_length=5)
    trope_ids: list[Identifier] = Field(default_factory=list, max_length=5)
    emotions: list[Emotion] = Field(default_factory=list, max_length=3)
    habit: Literal['Estoy comenzando', 'Estoy retomando la lectura', 'Leo ocasionalmente', 'Leo frecuentemente', 'Leo de manera intensiva'] | None = None
    favorite_work_ids: list[uuid.UUID] = Field(default_factory=list, max_length=5)
    favorite_google_books: list[GoogleFavorite] = Field(default_factory=list, max_length=5)
    theme: Literal['lavanda', 'dark'] = 'lavanda'

    @field_validator('genre_ids', 'trope_ids', 'emotions', 'favorite_work_ids')
    @classmethod
    def unique(cls, values):
        if len(values) != len(set(values)):
            raise ValueError('No repitas opciones u obras')
        return values

    def validate_step(self, step):
        if len(self.favorite_work_ids) + len(self.favorite_google_books) > 5:
            raise HTTPException(422, 'Selecciona hasta cinco libros')
        ids = [book.volume_id for book in self.favorite_google_books]
        if len(ids) != len(set(ids)):
            raise HTTPException(422, 'No repitas libros')
        for required, valid in ((1, bool(self.genre_ids)), (2, bool(self.trope_ids)),
                                (3, bool(self.emotions)), (4, bool(self.habit))):
            if step > required and not valid:
                raise HTTPException(422, 'Completa las selecciones de los pasos anteriores')


class ProgressUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    step: int = Field(ge=1, le=7)
    answers: Answers
    complete: bool = False


class SharingUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    shared: bool


class GuideUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    step: Literal['analysis', 'search', 'choose', 'add', 'library', 'manage', 'progress', 'notebook', 'completed', 'dismissed']
    book_ref: str | None = Field(default=None, min_length=1, max_length=200)


class VisualPreference(BaseModel):
    model_config = ConfigDict(extra='forbid')
    theme: str = Field(min_length=1, max_length=64, pattern=r'^[a-z0-9-]+$')


class InitialRecommendation(BaseModel):
    model_config = ConfigDict(extra='forbid')
    work_id: uuid.UUID
    explanation: str = Field(min_length=1, max_length=1500)


class InitialDNA(BaseModel):
    model_config = ConfigDict(extra='forbid')
    profile_name: str = Field(min_length=1, max_length=100)
    profile_description: str = Field(min_length=1, max_length=2000)
    preferred_genres: list[str] = Field(max_length=5)
    narrative_preferences: list[str] = Field(max_length=5)
    reading_motivations: list[str] = Field(max_length=6)
    explanation: str = Field(min_length=1, max_length=2000)
    analysis_version: Literal['onboarding-v1']
    recommendations: list[InitialRecommendation] = Field(min_length=5, max_length=10)


def now():
    return datetime.now(timezone.utc).isoformat()


def search_favorite_books(query, start_index=0):
    from app.modules.books.google_books import google_request
    from app.modules.books.policy import provider_budget
    from app.modules.books.router import is_spanish
    with provider_budget():
        result = google_request(query=query, start_index=start_index, language='es') if query.strip() else {'items': []}
    result['items'] = [item for item in result.get('items', [])
                       if is_spanish((item.get('volumeInfo') or {}).get('language'))]
    return result


def save_progress(db, user, data):
    # Fetch trusted details before acquiring catalog/user locks. Client metadata is display-only.
    from app.modules.books.evidence import ExternalReference, fetch_edition_evidence, BibliographicDataError
    from app.modules.books.policy import provider_budget
    from app.modules.books.resolution import resolve_favorite_work, IncorporationConflict
    evidence = []
    data.answers.validate_step(7 if data.complete else data.step)
    if data.complete and data.answers.favorite_google_books:
        db.rollback()
        try:
            for book in data.answers.favorite_google_books:
                with provider_budget():
                    evidence.append(fetch_edition_evidence(ExternalReference('google-books', 'volume', book.volume_id)))
        except BibliographicDataError as error:
            raise HTTPException(422, str(error)) from None
    if data.complete:
        from app.modules.books.canonical import lock_catalog_writes
        lock_catalog_writes(db)
    owner = db.scalar(select(User).where(User.id == user.id).with_for_update().execution_options(populate_existing=True))
    previous = dict(owner.onboarding or {})
    answers = data.answers
    answers.validate_step(7 if data.complete else data.step)
    for ids, model in ((answers.genre_ids, Genre), (answers.trope_ids, Trope)):
        available = set(db.scalars(select(model.id).where(model.id.in_(ids), model.active.is_(True))))
        if set(ids) - available:
            raise HTTPException(422, 'Selecciona opciones disponibles del catálogo')
    from app.modules.books.canonical import identity_snapshot
    imported = []
    selected_title = None
    try:
        for item in evidence:
            selected_title = item.title
            # Favorites select a work, not a pagination. Reuse the stored work
            # without overwriting edition metadata or existing reading progress.
            work = resolve_favorite_work(db, item)
            imported.append(work.id)
        db.flush()
    except (IncorporationConflict, BibliographicDataError) as error:
        db.rollback()
        LOGGER.warning('Onboarding favorite resolution conflict: %s', str(error))
        raise HTTPException(409, {'code': 'favorite_book_conflict',
            'message': f'No pudimos vincular «{selected_title or "este libro"}» con el catálogo porque sus datos bibliográficos no coinciden. Prueba otra edición del mismo libro.'}) from None
    snapshot = identity_snapshot(db)
    favorites = list(dict.fromkeys(snapshot.root(value) for value in [*answers.favorite_work_ids, *imported]))
    if data.complete:
        answers.favorite_google_books = []
    answers.favorite_work_ids = favorites
    normalized = answers.model_dump(mode='json')
    if previous.get('status') == 'completed' and not data.complete:
        owner.onboarding = {**previous, 'draft_answers': normalized, 'draft_step': data.step, 'updated_at': now()}
        db.commit()
        return read_progress(db, owner)
    fingerprint = content_hash({'version': 1, 'analysis_version': PROMPT_VERSION, 'recommendation_catalog': CATALOG_VERSION, 'answers': normalized | {'theme': None}})
    unchanged = previous.get('source_hash') == fingerprint
    # Catalog/prompt upgrades must not regenerate an already answered questionnaire.
    if previous.get('status') == 'completed' and previous.get('target') and previous.get('answers'):
        unchanged = unchanged or (previous['answers'] | {'theme': None}) == (normalized | {'theme': None})
    # A replay from another tab cannot reopen a completed questionnaire.
    completed = data.complete or previous.get('status') == 'completed'
    state = {**previous, 'version': 1, 'status': 'completed' if completed else 'in_progress',
             'step': data.step, 'answers': normalized, 'started_at': previous.get('started_at') or now(), 'updated_at': now()}
    state.pop('draft_answers', None)
    state.pop('draft_step', None)
    db.execute(delete(OnboardingFavorite).where(OnboardingFavorite.user_id == owner.id))
    db.add_all(OnboardingFavorite(user_id=owner.id, work_id=value) for value in favorites)
    if completed:
        if previous.get('status') != 'completed' and owner.role == 'lector':
            state['guide'] = {'version': 1, 'step': 'analysis', 'updated_at': now()}
        add_favorites_to_library(db, owner, favorites, snapshot)
        state['completed_at'] = previous.get('completed_at') or now()
        state['source_hash'] = previous.get('source_hash') if unchanged else fingerprint
        owner.visual_theme = answers.theme
        for model, values, column in ((FavoriteGenre, answers.genre_ids, 'genre_id'), (FavoriteTrope, answers.trope_ids, 'trope_id')):
            db.execute(delete(model).where(model.user_id == owner.id))
            for i, value in enumerate(values, 1):
                kwargs = {'user_id': owner.id, column: value}
                if model is FavoriteGenre:
                    kwargs['position'] = i
                db.add(model(**kwargs))
        if not unchanged:
            state.pop('recommendation_candidates', None)
            state.pop('recommendation_catalog', None)
            target = 'onboarding:' + fingerprint
            state['target'] = target
            settings = get_settings()
            db.execute(text("""UPDATE ia.jobs SET status='failed',error_code='obsolete_preferences',updated_at=now()
                WHERE owner_id=:owner AND job_kind='onboarding' AND status='pending' AND target<>:target"""),
                {'owner': owner.id, 'target': target})
            db.execute(text('''INSERT INTO ia.jobs(owner_id,target,job_kind,provider,model,prompt_version,not_before)
                VALUES (:owner,:target,'onboarding','gemini',:model,:prompt,now())
                ON CONFLICT(owner_id,target) DO UPDATE SET status='pending',error_code=NULL,not_before=now(),updated_at=now()
                WHERE ia.jobs.status='failed' AND ia.jobs.error_code='obsolete_preferences'
                  AND ia.jobs.attempts<:max_attempts'''),
                {'owner': owner.id, 'target': target, 'model': settings.gemini_model, 'prompt': PROMPT_VERSION,
                 'max_attempts': settings.ai_job_max_attempts})
    owner.onboarding = state
    db.commit()
    return read_progress(db, owner)


def add_favorites_to_library(db, owner, favorites, snapshot):
    """Trusted catalog works only; preserve existing memberships and reading history."""
    from app.modules.library.models import LibraryEntry, Reading
    entries = list(db.scalars(select(LibraryEntry).where(LibraryEntry.user_id == owner.id)))
    for work_id in favorites:
        root = snapshot.root(work_id)
        existing = next((entry for entry in entries if snapshot.root(entry.work_id) == root), None)
        # Never reset a reading or restore an intentionally archived membership.
        if existing is not None:
            continue
        entry = LibraryEntry(user_id=owner.id, work_id=root)
        db.add(entry)
        db.flush()
        db.add(Reading(library_entry_id=entry.id, work_id=root, edition_id=None,
                       status='pending', current_page=0, total_pages=None))
        entries.append(entry)


def sync_favorites_library(db, user):
    from app.modules.books.canonical import identity_snapshot, lock_catalog_writes
    lock_catalog_writes(db)
    owner = db.scalar(select(User).where(User.id == user.id).with_for_update().execution_options(populate_existing=True))
    state = owner.onboarding or {}
    if state.get('status') != 'completed':
        raise HTTPException(409, 'Completa primero el cuestionario')
    add_favorites_to_library(db, owner, (state.get('answers') or {}).get('favorite_work_ids', []), identity_snapshot(db))
    db.commit()
    return {'status': 'synced'}


def save_guide(db, user, data):
    owner = db.scalar(select(User).where(User.id == user.id).with_for_update().execution_options(populate_existing=True))
    state = dict(owner.onboarding or {})
    if state.get('status') != 'completed':
        raise HTTPException(409, 'Completa primero el cuestionario')
    previous = state.get('guide') or {}
    guide = {**previous, 'version': 1, 'step': data.step, 'updated_at': now()}
    if data.book_ref is not None:
        guide['book_ref'] = data.book_ref
    if data.step in {'completed', 'dismissed'}:
        guide['finished_at'] = now()
    else:
        guide.pop('finished_at', None)
    state['guide'] = guide
    owner.onboarding = state
    db.commit()
    return guide


def declared_evidence(db, state):
    answers = Answers.model_validate(state.get('answers', {}))
    def labels(model, ids):
        found = {item.id: item.name for item in db.scalars(select(model).where(model.id.in_(ids)))}
        return [found[value] for value in ids if value in found]
    favorites = []
    from app.modules.books.models import Author, WorkAuthor
    for work in db.scalars(select(Work).where(Work.id.in_(answers.favorite_work_ids))):
        authors = list(db.scalars(select(Author.name).join(WorkAuthor, WorkAuthor.author_id == Author.id)
                                 .where(WorkAuthor.work_id == work.id)))
        favorites.append({'title': work.title, 'authors': authors, 'categories': work.categories or [],
                          'description': (work.description or '')[:1500]})
    return {'genres': labels(Genre, answers.genre_ids), 'narrative_preferences': labels(Trope, answers.trope_ids),
            'emotions': answers.emotions, 'habit': answers.habit, 'favorites': favorites,
            'evidence_origin': 'Preferencias declaradas; no son lecturas registradas'}


def selected_books(db, ids):
    from app.modules.books.models import Author, WorkAuthor, Edition
    result = []
    for value in ids:
        work = db.get(Work, uuid.UUID(str(value)))
        if not work:
            continue
        authors = list(db.scalars(select(Author.name).join(WorkAuthor, WorkAuthor.author_id == Author.id)
                                 .where(WorkAuthor.work_id == work.id).order_by(WorkAuthor.position)))
        cover = db.scalar(select(Edition.cover_url).where(Edition.work_id == work.id, Edition.cover_url.is_not(None)).order_by(Edition.id).limit(1))
        result.append({'work_id': str(work.id), 'title': work.title, 'authors': authors, 'cover_url': cover})
    return result


def rank_candidates(candidates, evidence, favorite_ids, minimum=0):
    from unicodedata import normalize, combining
    import re
    def norm(value):
        return ''.join(c for c in normalize('NFKD', str(value).casefold()) if not combining(c))
    labels = [(label, [norm(label), *GENRE_ALIASES.get(norm(label), [])]) for label in evidence['genres']]
    ranked = []
    exploratory = []
    for item in candidates:
        if item['work_id'] in favorite_ids:
            continue
        categories = norm(' '.join(item.get('categories') or []))
        matched = [label for label, aliases in labels if any(re.search(r'(?<!\w)' + re.escape(alias) + r'(?!\w)', categories) for alias in aliases)]
        if matched:
            ranked.append((len(matched), {**item, 'explanation': 'Comparte tus géneros declarados: ' + ', '.join(matched)}))
        else:
            exploratory.append({**item, 'explanation': 'Una obra del catálogo para ampliar tu exploración literaria.'})
    result = [item for _, item in sorted(ranked, key=lambda value: (-value[0], value[1]['work_id']))[:40]]
    if len(result) < minimum:
        result.extend(sorted(exploratory, key=lambda item: item['work_id'])[:minimum - len(result)])
    return result


def candidates_for(db, user, state):
    """Discover external Spanish candidates without incorporating catalog rows."""
    from app.modules.books.google_books import safe_volume_info, valid_volume
    from app.modules.books.identity import bibliographic_title, canonical_work_key, canonical_book_title
    evidence = declared_evidence(db, state)
    favorites = {canonical_work_key(book['title'], book.get('authors')) or canonical_book_title(book['title']) for book in evidence['favorites']}
    queries = search_queries(evidence)
    db.rollback()  # Release reads before provider I/O.
    unique = {}
    for query in queries:
        try:
            result = search_favorite_books(query)
        except HTTPException:
            continue
        for item in result.get('items', []):
            if not valid_volume(item):
                continue
            info = safe_volume_info(item)
            title = bibliographic_title(info)
            key = canonical_work_key(title, info['authors']) or canonical_book_title(title)
            if key in favorites or key in unique:
                continue
            reference = {'provider': 'google-books', 'reference_type': 'volume', 'external_id': item['id']}
            unique[key] = {'work_id': str(uuid.uuid5(uuid.NAMESPACE_URL, 'google-books:' + item['id'])),
                'book_ref': item['id'], 'external_reference': reference, 'title': title,
                'authors': info['authors'], 'categories': info['categories'],
                'description': info.get('description'),
                'cover_url': (info['imageLinks'].get('thumbnail') or info['imageLinks'].get('smallThumbnail') or '').replace('http:', 'https:'),
                'explanation': 'Una sugerencia de Google Books para explorar tus afinidades.'}
    return rank_external_candidates(list(unique.values()), evidence)[:40]


def direct_generation_available(settings):
    from app.modules.analytics.generation_runtime import service_allowed
    return bool(settings.ai_provider == 'gemini' and settings.gemini_api_key.get_secret_value()
                and service_allowed(settings))


def generate_immediately(db, owner_id, target, *, provider=None, settings=None, session_factory=None):
    """One targeted provider attempt in the HTTP request, with no ETL dependency.

    Durable jobs are retained for idempotence, accounting and bounded retries;
    starting this attempt does not require a running scheduler or worker.
    """
    from app.modules.analytics.gemini_worker import process_one
    from app.core.database import SessionLocal
    resolved = settings or get_settings()
    if not target or (provider is None and not direct_generation_available(resolved)):
        return False
    def status():
        return db.execute(text('SELECT status FROM ia.jobs WHERE owner_id=:owner AND target=:target'),
                          {'owner': owner_id, 'target': target}).scalar()
    current = status()
    db.rollback()  # No HTTP transaction/row lock survives the provider call.
    if current == 'completed':
        return True
    deadline = time.monotonic() + resolved.onboarding_ai_timeout_seconds
    if current == 'pending':
        process_one(provider=provider, settings=resolved, owner_id=owner_id, target=target,
                    interactive=True, session_factory=session_factory or SessionLocal)
    # If another request/worker already claimed this exact version, share its result.
    while True:
        current = status()
        db.rollback()
        if current != 'processing' or time.monotonic() >= deadline:
            return current == 'completed'
        time.sleep(min(.2, max(0, deadline - time.monotonic())))


def complete_with_generation(db, user, data):
    result = save_progress(db, user, data)
    if not data.complete:
        return result
    owner_id = user.id
    if result.get('recommendation_source') == 'gemini':
        return result
    if result.get('recommendation_catalog') != CATALOG_VERSION:
        try:
            pool = candidates_for(db, user, result)[:20]
            owner = db.scalar(select(User).where(User.id == owner_id).with_for_update().execution_options(populate_existing=True))
            if (owner.onboarding or {}).get('target') == result.get('target'):
                owner.onboarding = {**owner.onboarding, 'recommendation_candidates': pool, 'recommendation_catalog': CATALOG_VERSION}
            db.commit()
        except Exception as error:
            db.rollback()
            LOGGER.warning('Google Books onboarding discovery unavailable: %s', type(error).__name__)
    try:
        generate_immediately(db, owner_id, result.get('target'))
    except Exception as error:
        # Registration stays complete even if provider startup/transport fails.
        db.rollback()
        LOGGER.warning('Immediate onboarding generation unavailable: %s', type(error).__name__)
    owner = db.get(User, owner_id)
    db.refresh(owner)
    return read_progress(db, owner)


def read_progress(db, user):
    state = dict(user.onboarding or {})
    job_row = db.execute(text('SELECT status,error_code FROM ia.jobs WHERE owner_id=:owner AND target=:target'),
                     {'owner': user.id, 'target': state.get('target', '')}).mappings().first()
    job = job_row['status'] if job_row else None
    latest = db.execute(text('''SELECT content,created_at,target FROM ia.analyses WHERE owner_id=:owner
        AND target LIKE 'onboarding:%' AND valid ORDER BY (target=:target) DESC,created_at DESC LIMIT 1'''),
        {'owner': user.id, 'target': state.get('target', '')}).mappings().first()
    # Read persisted external snapshots; polling never calls providers or imports books.
    content = latest['content'] if latest and latest['target'] == state.get('target') else {}
    # Snapshots are durable results, not a cache invalidated by code upgrades.
    candidates = [item for item in content.get('candidate_books', state.get('recommendation_candidates', []))
                  if item.get('external_reference', {}).get('provider') == 'google-books']
    recommendations = candidates[:10] if len(candidates) >= 5 else []
    dna = latest['content'] if latest else None
    recommendation_source = 'google_books'
    if content.get('recommendations'):
        explanations = {item['work_id']: item['explanation'] for item in dna['recommendations']}
        by_id = {item['work_id']: item for item in candidates}
        if not by_id and 'candidate_books' not in content:
            # Older analyses selected internal catalog works instead of external volumes.
            by_id = {item['work_id']: item for item in selected_books(db, explanations)}
        generated = [{**by_id[key], 'explanation': explanation} for key, explanation in explanations.items() if key in by_id]
        if 5 <= len(generated) <= 10:
            recommendations = generated
            recommendation_source = 'gemini'
    persisted = recommendation_source == 'gemini'
    return {**state, 'emotions': EMOTIONS, 'habits': HABITS, 'required': user.onboarding_required, 'ai_status': 'completed' if persisted else job or 'pending', 'dna': dna,
            'ai_available': direct_generation_available(get_settings()), 'ai_error_code': None if persisted else job_row['error_code'] if job_row else None,
            'recommendation_source': recommendation_source,
            'available_recommendation_count': len(candidates),
            'generated_at': latest['created_at'] if latest else None, 'recommendations': recommendations,
            'favorite_books': selected_books(db, (state.get('draft_answers') or state.get('answers') or {}).get('favorite_work_ids', []))}


def process_generation(db, provider, job, settings, budget):
    from app.modules.analytics.gemini_worker import _invoke, _request, ObsoleteJob, LeaseLost
    from app.modules.analytics.providers.base import PromptKind
    user = db.get(User, job['owner_id'])
    state = dict(user.onboarding or {})
    if state.get('target') != job['target'] or user.account_status != 'active':
        raise ObsoleteJob('obsolete_preferences')
    evidence = declared_evidence(db, state)
    candidates = state.get('recommendation_candidates') if state.get('recommendation_catalog') == CATALOG_VERSION else None
    if candidates is None:
        candidates = candidates_for(db, user, state)
    candidates = rank_external_candidates(candidates, evidence)[:40]
    # Persist discovery snapshots for fallback display even if Gemini is unavailable.
    db.refresh(user, with_for_update=True)
    if (user.onboarding or {}).get('target') != job['target']:
        raise ObsoleteJob('obsolete_preferences')
    user.onboarding = {**user.onboarding, 'recommendation_candidates': candidates, 'recommendation_catalog': CATALOG_VERSION}
    db.commit()
    if len(candidates) < 5:
        from app.modules.analytics.gemini_worker import PermanentJobError
        raise PermanentJobError('insufficient_matching_candidates')
    minimum = 5
    response_model = create_model('InitialDNARecommendations', __base__=InitialDNA,
                                  recommendations=(list[InitialRecommendation], Field(min_length=minimum, max_length=10)))
    payload = {'declared_preferences': evidence, 'minimum_recommendations': minimum, 'candidates': [
        {**{key: item.get(key) for key in ('work_id', 'title', 'authors', 'categories')},
         'description': (item.get('description') or '')[:600],
         'favorite_affinity': item.get('favorite_affinity', False)} for item in candidates],
        'selection_policy': {'consider_all': ['genres', 'narrative_preferences', 'emotions', 'habit', 'favorites'],
                             'minimum_recommendations': 5, 'maximum_recommendations': 10,
                             'diversity': 'within_questionnaire_affinities', 'fixed_genre': None}}
    system = RECOMMENDATION_SYSTEM
    result = _invoke(db, provider, _request(response_model, system, payload, settings, PromptKind.READER_PROFILE), budget, settings)
    parsed = response_model.model_validate(result)
    if set(parsed.preferred_genres) - set(evidence['genres']) or set(parsed.narrative_preferences) - set(evidence['narrative_preferences']):
        raise ValueError('Affinities must use declared preference labels')
    ids = [str(item.work_id) for item in parsed.recommendations]
    validate_selection(ids, candidates)
    # The provider call releases transactions; recheck ownership of the current generation under lock.
    db.refresh(user, with_for_update=True)
    if (user.onboarding or {}).get('target') != job['target'] or user.account_status != 'active':
        raise ObsoleteJob('obsolete_preferences')
    current = db.execute(text('SELECT status,attempts FROM ia.jobs WHERE id=:id FOR UPDATE'), {'id': job['id']}).mappings().one()
    if current['status'] != 'processing' or current['attempts'] != job['attempts']:
        raise LeaseLost('lease_lost')
    import json
    db.execute(text('''INSERT INTO ia.analyses(owner_id,target,version,data_hash,content,model,prompt_version,job_id,provider)
        VALUES (:owner,:target,1,:hash,CAST(:content AS jsonb),:model,:prompt,:job,'gemini')
        ON CONFLICT(owner_id,target,version) DO NOTHING'''),
        {'owner': user.id, 'target': job['target'], 'hash': state['source_hash'], 'content': json.dumps({**parsed.model_dump(mode='json'), 'candidate_books': candidates, 'recommendation_catalog': CATALOG_VERSION}),
         'model': job['model'], 'prompt': PROMPT_VERSION, 'job': job['id']})
    db.execute(text('''INSERT INTO ia.evidence(analysis_id,source_key,source_kind,source_id,source_hash)
        SELECT id,'onboarding:v1','declared_preferences',:owner,:hash FROM ia.analyses
        WHERE owner_id=:owner AND target=:target AND version=1 ON CONFLICT DO NOTHING'''),
        {'owner': user.id, 'target': job['target'], 'hash': state['source_hash']})
