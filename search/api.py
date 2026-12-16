"""Independent search and opt-in token-protected local administration."""
import hmac
import os
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .admin import CrawlController
from .crawler import CrawlConfig
from .index import Index

ROOT = Path(__file__).parent


class Seed(BaseModel):
    url: str = Field(min_length=1, max_length=8192)


class CrawlOptions(BaseModel):
    max_pages: int = Field(50, ge=1, le=10000)
    max_per_origin: int = Field(25, ge=1, le=10000)
    max_depth: int = Field(2, ge=0, le=10)
    delay: float = Field(1, ge=.1, le=3600)
    timeout: float = Field(10, ge=.1, le=120)
    retries: int = Field(1, ge=0, le=3)


def create_app(path=None, admin_token=None):
    db = Index(path or os.environ.get('PARWARE_SEARCH_DB', 'parware-search.sqlite3'))
    app = FastAPI(title='Parware Search', version='0.6')
    controller = CrawlController(db)
    token = admin_token if admin_token is not None else os.environ.get('PARWARE_SEARCH_ADMIN_TOKEN', '')
    if token and len(token) < 16: raise ValueError('Admin token must have at least 16 characters')
    app.state.index = db
    app.mount('/static', StaticFiles(directory=ROOT / 'static'), name='static')

    @app.get('/')
    def home(): return FileResponse(ROOT / 'static' / 'index.html')

    @app.get('/api/health')
    def health():
        with db.connect() as conn: count = conn.execute('SELECT COUNT(*) FROM documents').fetchone()[0]
        return {'status': 'ok', 'documents': count}

    @app.get('/api/search')
    def search(q: str = Query('', max_length=500), page: int = Query(1, ge=1, le=10000),
               size: int = Query(10, ge=1, le=50), language: str = Query('', pattern='^(|ar|en)$'),
               result_type: str = Query('page', pattern='^page$'), ranker: str = Query('bm25', pattern='^(bm25|tfidf)$')):
        results, total = db.search(q, page, size, language, ranker=ranker)
        return {'query': q, 'page': page, 'size': size, 'total': total, 'result_type': result_type, 'ranker': ranker, 'results': results}

    @app.get('/api/suggest')
    def suggest(q: str = Query('', max_length=100)):
        # Suggestions derive solely from the local indexed vocabulary.
        from .text import tokens
        prefix = tokens(q)[-1] if tokens(q) else ''
        if not prefix or len(prefix) < 2: return {'suggestions': []}
        with db.connect() as conn:
            rows = conn.execute('SELECT term, COUNT(*) AS df FROM postings WHERE term >= ? AND term < ? GROUP BY term ORDER BY df DESC, term LIMIT 8', (prefix, prefix + '\U0010ffff')).fetchall()
        return {'suggestions': [r[0] for r in rows]}
    def require_admin(x_parware_admin_token: str = Header(default='')):
        if not token:
            raise HTTPException(status_code=503, detail='Administration is disabled')
        if not hmac.compare_digest(x_parware_admin_token.encode(), token.encode()):
            raise HTTPException(status_code=401, detail='Unauthorized')

    @app.get('/api/admin/status', dependencies=[Depends(require_admin)])
    def admin_status(): return controller.status()

    @app.get('/api/admin/seeds', dependencies=[Depends(require_admin)])
    def list_seeds(): return {'seeds': controller.seeds()}

    @app.post('/api/admin/seeds', dependencies=[Depends(require_admin)])
    def add_seed(seed: Seed):
        try: return {'url': controller.add_seed(seed.url)}
        except ValueError as exc: raise HTTPException(400, str(exc)) from exc
        except RuntimeError as exc: raise HTTPException(409, str(exc)) from exc

    @app.delete('/api/admin/seeds', dependencies=[Depends(require_admin)])
    def remove_seed(seed: Seed):
        try: controller.remove_seed(seed.url)
        except ValueError as exc: raise HTTPException(400, str(exc)) from exc
        except RuntimeError as exc: raise HTTPException(409, str(exc)) from exc
        return {'removed': True}

    @app.post('/api/admin/crawl/start', dependencies=[Depends(require_admin)], status_code=202)
    def start_crawl(options: CrawlOptions):
        try:
            controller.start(CrawlConfig(max_pages=options.max_pages, max_per_origin=options.max_per_origin,
                                         max_depth=options.max_depth, delay=options.delay, timeout=options.timeout, retries=options.retries))
        except ValueError as exc: raise HTTPException(400, str(exc)) from exc
        except RuntimeError as exc: raise HTTPException(409, str(exc)) from exc
        return {'state': 'running'}

    @app.post('/api/admin/crawl/stop', dependencies=[Depends(require_admin)])
    def stop_crawl(): return {'state': controller.stop()}

    @app.post('/api/admin/queue/retry-failed', dependencies=[Depends(require_admin)])
    def retry_failed():
        try: count = controller.retry_failed()
        except RuntimeError as exc: raise HTTPException(409, str(exc)) from exc
        return {'requeued': count}

    @app.post('/api/admin/queue/discard', dependencies=[Depends(require_admin)])
    def discard_queue():
        try: controller.discard_queue()
        except RuntimeError as exc: raise HTTPException(409, str(exc)) from exc
        return {'status': 'discarded'}

    @app.post('/api/admin/index/rebuild', dependencies=[Depends(require_admin)])
    def rebuild_index():
        try: controller.rebuild()
        except RuntimeError as exc: raise HTTPException(409, str(exc)) from exc
        return {'status': 'rebuilt'}

    return app


app = create_app()
