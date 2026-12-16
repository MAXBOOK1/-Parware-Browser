# Parware Search 0.6

**Parware Search** is an independent, bilingual search engine under active development, designed to deliver relevant search results in Arabic and English. It features controlled web crawling, content indexing, and intelligent ranking using BM25, TF-IDF, and PageRank. With a deliberately limited index and a focus on reliability, privacy, and search quality, Parware Search aims to become the default search engine for Parware Browser.

It does not call a third-party search provider or change the browser or WebView2.
It is not internet-scale or production-ready.

## Setup

From the repository root with Python 3.10+, first create an isolated virtual
environment and activate it:

```sh
python -m venv search/.venv
# Linux/macOS:
. search/.venv/bin/activate
# Windows PowerShell (use instead of the preceding activation line):
# search\.venv\Scripts\Activate.ps1
```

Then install the dependencies and run the service:

```sh
python -m pip install -r search/requirements.txt
python -m uvicorn search.api:app --host 127.0.0.1 --port 8000 --workers 1
```

Open `http://127.0.0.1:8000/` on the same machine. The initial index is empty.
To populate it, stop the service and crawl a site you are explicitly authorized
to use (the following is a placeholder, not a seed):

```sh
python -m search --db parware-search.sqlite3 --max-pages 20 --per-origin 20 --depth 1 https://YOUR-PERMITTED-SITE/
```

Restart the same Uvicorn command. To run the search-specific tests:

```sh
python -m unittest discover -s search/tests -v
```

Replace the example with an explicitly authorized, public seed. There are no
default seeds. The crawler does not follow redirects or crawl outside the exact
scheme, host and port of an explicit seed. Links to external origins are kept
for the graph but not crawled unless those origins are explicitly seeded. The
CLI and service must point to the same index (`--db` and `PARWARE_SEARCH_DB`,
respectively). Tests use only loopback HTTP and temporary databases. The clean
setup and search-specific tests were exercised on Linux with Python 3.11;
Windows setup and locking have not been verified.

## Administration API

Administration is disabled unless the service is started with a strong,
random `PARWARE_SEARCH_ADMIN_TOKEN` of at least 16 characters in its
**environment**. Keep the token private; do not put it in URLs or scripts.
Send it in the `X-Parware-Admin-Token` header over a trusted local connection.
Use the interactive `/docs` API schema or a local HTTP client for:

- `GET/POST/DELETE /api/admin/seeds` (POST and DELETE JSON: `{"url":"..."}`).
  Adding a seed is an explicit authorization decision. Removing one prevents
  future crawls; it does **not** delete previously indexed documents.
- `POST /api/admin/crawl/start` with JSON options such as
  `{"max_pages":20,"max_per_origin":20,"max_depth":1,"delay":1}`.
  This revisits the saved seeds; changed documents update, unchanged documents
  do not rewrite their postings. It does not discover all documents anew if
  depth or page limits prevent reaching them.
- `POST /api/admin/crawl/stop`, `GET /api/admin/status` (queue counts, states
  and up to 50 recent per-URL errors), `POST /api/admin/index/rebuild` (rebuild
  local postings and PageRank, **not** recrawl), and
  `POST /api/admin/queue/discard` (abandon pending work, preserving documents),
  and `POST /api/admin/queue/retry-failed` (requeue failed tasks without
  repeating completed ones; then start with the same seeds and settings).

The durable SQLite queue stores URL, depth and state. Resume after a restart by
starting with the **same seed URLs and exact options**; changes require first
explicitly discarding the queue. Each invocation observes its page/per-origin
budgets; if work remains the admin state is `paused`. Completed queues start a
fresh crawl on the next invocation. An OS file lock prevents concurrent crawler
owners of the same database; on process death the lock is released and claimed
work is retried on the next start. Page updates and discovered links are not a
single transaction: interruption between them causes at-least-once refetch,
not exactly-once processing. Discovered URLs are persisted atomically with
task completion; the former silent queue-size truncation was removed, so disk
use can grow with the discovered collection. Failed URLs have a separate queue
state and are recorded, but are not automatically retried within that crawl.
Authorized administrators may explicitly requeue failed tasks; the saved seed
and configuration signature remains required on resume. The persisted lock file should
not be deleted while a crawler might be running. File locking assumes a local
filesystem with working OS locks; network filesystems are not supported. Stop
interrupts rate-limit waits, not an in-flight DNS, socket read, parse or SQLite
operation. The crawler is resumed explicitly, not automatically on service
startup. A process crash does not persist the admin controller state itself.

The admin token does not make this a hardened internet-facing service: there
is no TLS, authorization model, CSRF protection for arbitrary deployment,
rate limit, IP isolation or DNS-rebinding defense. Bind to loopback, use only
on a trusted machine, and never give untrusted users seed control. For a
sandboxed preview only, bind to `0.0.0.0` without enabling administration.

## Crawler and indexing limits

The crawler checks robots groups, longest-match, wildcard/end-anchor,
percent encoding, crawl-delay and request-rate. A missing robots file
(404/410) permits crawling; other failures (including 401/403), and redirects,
fail closed and mark the affected task failed for explicit retry without
deleting the previously indexed content. The custom parser is not a certified RFC 9309 implementation;
ambiguous encodings or unusual server policies require further testing. Robots
cache is per run. It does not follow redirects, attempts to skip login URLs,
discards password forms, and respects noindex/nofollow; this is not a complete
login/sensitive-page detector. Use only sites you are authorized to crawl.

A bounded request count includes robots and retries. Per-origin request slots
are serialized in SQLite across restarts and rate-limit waits are cancellable.
Origin means scheme + host + port, not a registrable domain; separate origins
can have separate limits. Clock changes, concurrent processes that have already
reserved slots before a newly discovered robots delay, and abrupt network
failures limit the guarantees. HTTP 429 is not retried. Limits, timeouts and
bounded retries apply; stopping cannot forcibly terminate a blocked OS call.

Canonical links do not cause the fetched page to be attributed to another URL:
a same-origin canonical target is fetched separately after robots checks. A
cycle or unreachable target may result in no indexed document. Legacy 0.1
canonical aliases cannot always be reconstructed or removed automatically;
inspect/re-crawl the corpus if upgrading. Exact normalized-text hashes detect
identical documents, not near duplicates. The tokenizer migration rebuilds
postings and hashes transactionally on first opening an older database; back up
valuable databases before upgrading. Unicode normalization, Arabic diacritic
removal and stop words are basic, not linguistic stemming or morphology.

See `RANKING-EVALUATION.md` for a reproducible small-fixture evaluation.
BM25 uses body length, weighted title/heading frequencies and a separate
PageRank over indexed-to-indexed edges. Partial query matches are discounted;
TF-IDF uses log-scaled term frequency. `ranker=tfidf` selects TF-IDF instead
of the default `ranker=bm25` for `/api/search`. The only
currently indexed result type is `page`; language is derived from HTML `lang`.
Snippets and suggestions are built from indexed content. SQLite contains
public page content and URLs; protect and back it up appropriately.

## Parware Browser integration (development)

The browser defaults to the separately started Parware Search service at
`http://127.0.0.1:8000/`; it does not start the service automatically. Install
`search/requirements.txt` in the environment used to start the service and
run Uvicorn as above. In browser Settings → Startup and Homepage → Search
provider, choose Bing to use the previous external provider instead. Both the
address bar and home-page search follow this preference; direct web addresses
continue to navigate normally. If the local service is not running, WebView2
reports a navigation error; no external fallback is silently used.

The loopback service is not authenticated by the browser. Another local
process could bind port 8000 and receive search terms; use only a trusted local
machine, keep administration disabled unless required, and avoid entering
secrets as search queries. Search terms appear in the local URL and may be
retained in browser history or service logs. The integration, rendered result
page, error handling and layout require real Windows/WebView2 verification;
tests using a simulated DOM or bridge do not prove native integration.

### Windows verification checklist — not yet executed

1. Set up the browser and WebView2 as described in the browser build guide.
   In a separate terminal, activate the Search environment and start the
   loopback service using the command above. In another terminal start
   `python -m parware` in the browser environment.
2. Search English, Arabic and mixed queries from both the address bar and the
   home page. Verify actual rendered result links, empty results and language
   direction; the index must have authorized pages for non-empty results.
3. Navigate to an explicit HTTPS URL and a bare host and verify they are not
   sent as search queries. Change the provider to Bing in Settings and verify
   it persists after restarting the browser.
4. Stop the local service and search again. Check the actual WebView2 failure
   page and browser status, then restart the service and retry. A port conflict
   or WebView2 policy may produce a different failure than a stopped service.
5. Record Windows, Python, WebView2 Runtime and build versions, output and any
   failures. Until this is performed, do not claim native integration works.
