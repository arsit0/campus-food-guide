# Backend V1.0

This directory contains the BE-00 foundation, BE-02 catalog, BE-03 ordinary-user authentication, BE-04 ratings/favorites, BE-08a administrator authentication and BE-08b phase-one restaurant/dish management.

## Confirmed stack

- Python 3.12
- FastAPI
- SQLAlchemy 2.x, synchronous sessions
- Pydantic 2.x and pydantic-settings
- MySQL 8.0.46 with PyMySQL
- pytest

Dependency ranges are recorded in requirements.txt. CI installs them in a clean Python 3.12 environment.

## Local setup

Run these commands from this directory:

1. Create and activate a Python 3.12 virtual environment.
2. Copy .env.example to .env and set the local MySQL connection values.
3. Install dependencies with: python -m pip install -r requirements.txt
4. Start the API with: uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
5. Check liveness at http://127.0.0.1:8000/health and readiness at http://127.0.0.1:8000/health/ready.

The readiness endpoint executes SELECT 1 against the configured database. It returns only a generic unavailable status when the connection fails; it never returns credentials or connection details.

## Database safety

- Read database/README.md before initializing or upgrading any database.
- CI creates an isolated, disposable MySQL 8.0.46 database, then applies the repository schema and migrations 002, 003, and 004.
- Do not run initialization scripts against an existing development or production database as a shortcut.
- SQLAlchemy reflects and maps the existing 15 tables. It does not create, alter, or drop tables.
- Do not use Base.metadata.create_all(), Alembic autogeneration, or ORM-driven schema changes. Structural changes remain reviewed SQL migrations.

For database integration tests, set RUN_DB_INTEGRATION=1 and configure APP_DB_* environment variables to point to an isolated test database. Without that flag, database integration tests are skipped.
The identity concurrency tests also observe real InnoDB waits. The isolated test account needs
read access to performance_schema.data_lock_waits, data_locks and threads on that instance.
These are test-only permissions and are not required by the application.

## BE-00 scope

Included: application startup, settings, database engine/session lifecycle, reflection-only ORM mapping, request IDs, common success/error/pagination helpers, safe exception handling, log redaction, CORS configuration, health checks, unit tests, and MySQL-backed CI.

The foundation is shared by the catalog and user authentication modules. Admin endpoints, image upload, data import and production deployment are separate modules.

## BE-03 ordinary-user login

Configure APP_WECHAT_APP_ID and APP_WECHAT_APP_SECRET on the server and set
APP_USER_JWT_SECRET to a randomly generated secret of at least 32 UTF-8 bytes.
Missing/short signing keys fail closed for authentication; public browsing remains available.
Never commit .env or credentials, and never put the AppSecret/signing key in the mini-program.

POST /api/auth/wechat accepts only JSON {"code":"wx.login() temporary code"}.
The server calls WeChat jscode2session with a five-second timeout, without retries or redirects.
The response contains access_token, token_type=Bearer, expires_in=604800, UTC expires_at,
and user (user_id, nickname, avatar_url, role). The JWT only contains sub, role, iat, exp, iss.
GET /api/me requires Authorization: Bearer <token> and returns user_id, nickname,
avatar_url, role, created_at from the database. Every request rechecks the current role and status.
There is no logout, refresh token or profile editing endpoint in this module.

For local development only, set APP_ENVIRONMENT=development and
APP_WECHAT_MOCK_LOGIN_ENABLED=true. Only dev-user-1 and dev-user-2 are accepted,
mapping to dev-openid-user-1 and dev-openid-user-2. The switch defaults to false;
any environment other than development rejects enabling it. Mock login still needs a signing key.

CI sets APP_ENVIRONMENT=test and explicitly disables mock login. Automated tests inject
httpx.MockTransport and block the real HTTP transport; no real WeChat credentials are needed.
Run python -m pytest -q, with RUN_DB_INTEGRATION=1 and APP_DB_* pointing at the isolated
MySQL 8.0.46 test database for the full BE-00/02/03 suite.

Authentication errors use the common error/request_id envelope: missing token AUTH_REQUIRED,
invalid token/code AUTH_INVALID, expired token AUTH_EXPIRED (401); disabled account
ACCOUNT_DISABLED and wrong role/admin token FORBIDDEN (403). Upstream/configuration failures
return INTERNAL_ERROR (500). Responses and logs never include upstream credentials or raw errors.
SQL engine logging hides bound parameters, including OpenID; WeChat request URLs are redacted.

Before release integration, manually verify two real wx.login() identities using credentials
configured outside Git. This manual verification is separate from the automated suite.

## BE-04 ratings and favorites

Ordinary-user Bearer authentication is required for POST /api/dishes/{dish_id}/rating,
POST/DELETE /api/restaurants/{restaurant_id}/favorite and POST/DELETE /api/dishes/{dish_id}/favorite.
Ratings accept only a JSON numeric score from 1 to 5 with at most two decimal places;
repeat ratings update the original row. Favorite writes are idempotent and accept no identity fields.
GET /api/me/favorites requires type=restaurant|dish|note and supports page/page_size;
note temporarily returns an empty page. Lists sort by favorite created_at DESC then target ID DESC.
Offline favorites remain in the user's private list and can be removed; POST rejects offline targets.

Catalog GETs support optional ordinary-user Bearer tokens and return real my_score/is_favorited.
Omitting Authorization keeps anonymous defaults; an invalid/expired/disabled identity returns the
BE-03 error instead of falling back to anonymous. Category listing is unchanged.
Details, request/response examples and full regression results are in docs/BE-04_* at repository root.

## BE-08a administrator authentication

Install the updated requirements (argon2-cffi and FastAPI>=0.121.1). Admin auth uses the
existing app_user/admin_credential/admin_session tables from Migration 004; it never creates tables.
Initialize an account interactively from backend with python -m app.cli.create_admin.
There are no arguments, default accounts, password environment variables or registration endpoints.
Passwords are entered twice with getpass; the command refuses an echoing fallback terminal.
See docs/BE-08A_CLI_GUIDE.md at repository root for the operator procedure.

POST /api/admin/auth/login accepts username/password. Usernames use the owner-confirmed
Migration 004 regex ^[a-z0-9][a-z0-9._-]{2,31}$; neither username nor password is trimmed.
Argon2id uses memory=65536 KiB, iterations=3, parallelism=1. Five failed attempts lock the
account for 15 minutes; unknown accounts use a fixed, unassociated dummy PHC verification.
Every login failure has the same AUTH_INVALID response. Successful logins return a new adm_
opaque token for eight hours; only its SHA-256 digest is stored.

GET /api/admin/me validates the admin Bearer session and returns user_id/username/role/status.
POST /api/admin/auth/logout revokes only the current session. Disabled credentials/users or
lost admin roles revoke all sessions when detected; re-enabling does not revive revoked tokens.
Admin tokens cannot authenticate ordinary-user writes, and ordinary-user JWTs cannot authenticate
protected administrator routes. The auth module provides no refresh or public password reset API.

Future admin routes must use Depends(get_current_admin, scope='function') and share the get_db
Session without committing early. Identity locks are acquired before session locks and held
through the endpoint; dependency teardown commits before a successful response is sent.
Use python -m app.cli.admin_access for administrator disable/restore operations, as described
in docs/BE-08A_CLI_GUIDE.md. Direct SQL status edits bypass transactional session revocation.

## BE-08b phase one: official restaurants and dishes

GET /api/admin/restaurants, GET/PATCH /api/admin/restaurants/{restaurant_id},
GET /api/admin/dishes and GET/PATCH /api/admin/dishes/{dish_id} require an administrator token.
Responses use the complete AdminRestaurant/AdminDish fields in API_CONTRACT_V1.0 section 3.5.
Lists support optional status=active|offline and standard page/page_size (1/20, maximum 100).
Omitting status returns both states. Dish lists also support restaurant_id and category_id.
Results have stable primary-key ascending order and count only matching records.

PATCH accepts only the contract's editable fields and requires at least one field. Omitted fields
remain unchanged; nullable fields can be cleared explicitly with null. Coordinates must be supplied
as a pair of finite JSON numbers in GCJ-02. Numeric capacity/precision and text lengths follow the
existing columns; unrepresentable values are rejected instead of silently rounded or truncated.
Dish restaurant/category references must exist; existing offline references are allowed.
updated_by comes from the authenticated administrator; import_code and creation/audit fields
cannot be supplied. Restaurant offline changes do not cascade to dish states.

Ordinary metadata updates only flush; get_current_admin with function scope owns commit/rollback.
For new image references, the exception described below commits the shared Session inside the file
lease before it marks the manifest attached. No changes to public user APIs or migrations.
Reviews, submissions, notes, category CRUD and uploads are outside this phase.
See docs/BE-08B_PHASE1_FRONTEND_GUIDE.md and the matching implementation/test reports and API examples.

## BE-05 image upload and local storage

Install the updated requirements (Pillow and python-multipart). POST /api/uploads/images accepts
multipart file plus purpose (restaurant_cover/dish_image/note_image), one image per request.
Use an ordinary-user JWT for all purposes; administrator adm_ sessions allow only cover/dish images.
Authentication delegates to the existing dependencies; no new login or business endpoints are added.
The response data contains image_path, url, mime_type and final size_bytes. JPEG/PNG/WebP are decoded
and validated; client names/MIME are ignored. HEIC/HEIF are rejected with 415.

Copy upload settings from .env.example. Provisional development defaults are 8 MiB, 16 million
decoded pixels (summed across animation frames), edge 8192, compression threshold 512 KiB,
quality 85 and temporary retention 24 hours. Non-development/test environments require an explicit
HTTPS public URL and all six numeric settings. Paths are relative to startup cwd when configured
as relative paths; start from backend. Keep metadata and staging private, with persistent storage.
The static /uploads mount serves UUID image URLs; anyone holding a URL can read it.

Below the threshold, bytes remain unchanged except the owner-approved EXIF Orientation != 1
exception: orientation is physically applied and the same format is re-encoded once. Threshold
compression and EXIF normalization reasons are distinct in manifests. Re-encoding removes EXIF/GPS
and preserves transparency, dimensions/aspect (apart from orientation swaps), with no upscaling.
Unchanged files retain their original metadata. size_bytes always describes the actual stored file.

Run python -m app.cli.cleanup_uploads for a dry-run; only --apply deletes expired unreferenced
temporary files and repairs referenced manifests to attached. All five existing DB image fields
are checked before deletion. Deletion failures retain metadata for retry; attached files are kept.
No scheduler is installed. For future business writes, use LocalStorageService.reference_lease
before DB record locks, commit within the context, then let it mark attached. Do not nest file locks.
DB-commit/manifest-update crash recovery is performed by cleanup's database reference scan.

See docs/BE-05_IMPLEMENTATION_REPORT.md, BE-05_TEST_REPORT.md, BE-05_API_EXAMPLES.json and
BE-05_FRONTEND_GUIDE.md for configuration, helper semantics, limitations and real test results.

## BE-08b image reference validation

The existing administrator restaurant/dish PATCH endpoints now validate new non-null image paths
with BE-05 LocalStorageService.reference_lease. Upload with the same administrator session first:
restaurant_cover for cover_image_path; dish_image for image_path. Other owners/purposes return 403;
invalid paths, missing/corrupt manifests or files, and previously attached new references return 400.
Omitted fields retain the path, null clears it without deleting the file, and an identical current
path (including a legacy imported path) needs no manifest. A concurrent third-path change detected
after an identical initial read returns 409 CONFLICT; reload before retrying.

New references use an ordinary read, then the file lease, then the business row lock, flush/serialize
and shared-Session commit inside that lease. The auth dependency's later commit is empty. Auth
last_used and the business update commit or roll back together. Commit-before-archive failures
return an error; cleanup can repair a temporary manifest from an intact DB-referenced file. Reload
the resource after a network/server error before retrying because the DB may already have committed.
Do not reuse an attached image for a different record. Public API fields and authentication are unchanged.
New bindings also pass the shared Session into reference_lease: inside its file lock, current
FOR SHARE reads check all five business image fields before the target row lock. A temporary
manifest already referenced by another record returns 409 CONFLICT, including the commit-before-
archive recovery window. Only the current target record is excluded; query errors reject the write.

See docs/BE-08B_IMAGE_REFERENCE_VALIDATION_REPORT.md and the matching TEST_REPORT for lock order,
failure recovery, the complete regression results and CI delivery records. No frontend code was changed.

Implementation 3bf3dec passed its initial 448 tests; the subsequent reuse fix brought the baseline
to 471. PR #12 is merged into 0323ea0; the reports retain the original implementation/CI evidence.

## BE-06 ordinary-user submissions

POST /api/submissions/restaurants accepts name/address plus optional description/cover_image_path;
users never submit coordinates. POST /api/submissions/dishes accepts restaurant_id/category_id/
dish_name plus optional description/price/image_path. Both require an ordinary-user JWT, reject
extra fields, derive user_id from authentication, and create only pending submission rows.
Active official restaurants and active categories are required for dish submissions. Prices are
JSON numbers within DECIMAL(10,2), never strings or silently rounded. No official data is created.

GET /api/me/submissions supports optional type=restaurant|dish and page/page_size (1/20, max 100).
Omitting type uses global UNION ALL pagination: created_at descending, restaurant first on ties,
then submission_id descending. Full records are fetched in at most two batches in the same request
RR snapshot as count/page keys. Responses retain nulls, numeric decimals and UTC Z timestamps.
History includes all three review statuses regardless of official-object visibility. Keys are
(type, submission_id), since the two tables can have the same ID. No editing/review API is added.

Optional images must first be uploaded by that user with restaurant_cover or dish_image. Creation
passes the same Session to reference_lease and never supplies current_reference. The file lock and
existing five-field current-read reuse scan precede business locks; recheck user, restaurant,
category in that fixed order with current shared reads. Flush/refresh, serialize and commit occur
inside the lease. Pre-commit failures roll back before leaving the lease; archive failures after
commit preserve the DB reference for cleanup repair. No-image creation uses the same transaction
checks without touching storage. GET does not commit business writes.

On 500/network failure, check your submission list before retrying: there is no idempotency key.
Rejected resubmission creates a new row and requires a newly uploaded image when using an image.
BE-06_IMPLEMENTATION_REPORT.md, BE-06_TEST_REPORT.md, BE-06_API_EXAMPLES.json and
BE-06_FRONTEND_GUIDE.md in docs contain the full handoff. Admin review, BE-07, real-device checks
and deployment are not part of this implementation.

BE-06 implementation d203027 passed all 659 tests locally and in Push/PR CI. PR #13 is merged
into 51913a6; the BE-06 reports retain the original implementation SHA and CI evidence.

## BE-07 community notes

POST /api/notes publishes a pending note with strict title/content and optional image_paths (0-9,
distinct). Upload each image as the same ordinary user with purpose=note_image first. Zero-image
publication never constructs storage. Multi-image publication uses one batch_reference_lease,
requires the shared Session, validates every file/owner/purpose/current DB reference before any
business write, then rechecks the user and commits all note/image rows before archiving manifests.
No nested single-image leases are used. Partial archive failure returns 500 with all DB rows
committed; existing cleanup repairs the remaining temporary manifests after integrity checks.

GET /api/notes and /api/notes/{id} show only approved, undeleted notes. Optional valid ordinary-user
tokens personalize flags; invalid tokens never fall back to anonymous. GET /api/me/notes shows only
the current user's undeleted notes and status/review fields. Public/favorite responses expose full
content, author, ordered images, like_count and personal flags; they expose no review or favorite
counts. Lists batch related data in one request RR snapshot; note favorites use favorite-created
time descending then note ID descending. The existing /api/me/favorites?type=note branch is active.

POST/DELETE /api/notes/{id}/like and /favorite are idempotent and accept only the existing empty-body
convention. Both require a currently active ordinary user and approved/undeleted target. Writes
lock user then note; likes use a current-read count inside the transaction. Notes cannot be edited;
there are no topics, comments, restaurant/dish links, liked-notes list, or administrator review API.

DELETE /api/notes/{id} locks file -> user -> note -> child relations, atomically retains the note
and its review history, sets deleted_at and clears images/likes/favorites. Before those DB changes,
an atomic durable job records server-read image paths under APP_UPLOAD_METADATA_ROOT/deletions/.
After commit, the same file lock covers current-read checks of the deleted note/owner and all five
business reference fields before removing each image, then its manifest. Files are never removed
before commit. Only an explicit job may delete attached note images; unrelated files are untouched.

File failures may still return logical deletion success. Pending jobs survive partial deletion or
process interruption; a held UUID URL may temporarily remain readable until cleanup succeeds.
Pending deletion jobs also block fresh bindings, including temporary images after archive failure.
Verified uncommitted jobs are cancelled without deleting valid note files. Invalid/owner-mismatched/
missing-note jobs and DB lookup failures fail closed, remain private and report errors. An invalid
historical DB image path rejects deletion without touching the DB or files; investigate server data.

From backend, run `python -m app.cli.cleanup_uploads` for dry-run; add `--apply` to retry jobs and
perform the original temporary cleanup. No scheduler is installed. Original candidates/deleted/
repaired/errors counters are retained; only when jobs exist, output adds deletion_tasks,
deletion_candidates, deletion_paths, deletion_completed and deletion_cancelled. Path counts include
already-absent paths handled idempotently. Errors cause exit 1. Dry-run changes no jobs/manifests/
images/DB. Corrupt or unreadable jobs conservatively block new note-image bindings until repaired.
Keep the entire private metadata directory (including jobs) and uploads on persistent backed-up
storage. The default backend/.upload_metadata/ is already Git-ignored; never expose it via static
hosting. UUID image URLs are public to their holders, not authenticated private previews.

See docs/BE-07_IMPLEMENTATION_REPORT.md, BE-07_TEST_REPORT.md, BE-07_API_EXAMPLES.json and
BE-07_FRONTEND_GUIDE.md for evidence and handoff. Real-device checks, manual integration and
deployment are not claimed complete; BE-08b review remains a separate task.

## BE-08b stage 2: submission and community-note review

The twelve /api/admin submission/note list, detail and approve/reject/offline routes use the existing
function-scoped administrator authentication and shared synchronous Session. Submission lists require
type=restaurant|dish; all review lists default to status=pending, page=1, page_size=20 (maximum 100).
Submission lists add author summaries, while detail/reject resources retain the frozen Submission
fields. Approvals return {submission, restaurant|dish}; note operations return AdminNote.

Only pending submissions may be reviewed. Restaurant approval requires numeric GCJ-02 latitude and
longitude, optional location_note; the Web administrator must verify the actual POI/branch. Source
is admin_map_poi_search and accuracy is null. Dish approval requires an explicit {} body, rechecks
active restaurant/category, and sets initial_score=null. No client identity/review/status/image
replacement fields are accepted. Rejection requires nonblank review_note (1-500 characters).

Approvals retain auth identity locks, acquire the storage file lock before business locks, validate
the submitted image's original user ownership/purpose/manifest/bytes, create the official record,
update review fields and commit the same Session inside the file lock. This controlled inheritance
retains both historical and official paths; it does not expose arbitrary image rebinding. Temporary
manifests after a committed submission archive failure are allowed and repaired by existing cleanup.
No new archive step or post-commit file failure window is introduced.

Notes permit pending -> approved/rejected and approved -> offline only. Rejection requires
review_comment; approve/offline require explicit {}. Lists exclude deleted notes; ID detail keeps
read-only history. Review shares the existing note row lock with deletion/likes/favorites and never
edits content/images or restores deletion. Offline keeps interactions and hides public content.

Narrow PATCH correction: if a restaurant change involves coordinates/source/accuracy, its effective
admin_map_poi_search source requires null accuracy. Switching from measured accuracy to POI must
explicitly submit location_accuracy_m:null; zero is not unknown. Unrelated edits to legacy data are
allowed. Other real measurement sources retain nonnegative accuracy support.

See docs/BE-08B_REVIEW_IMPLEMENTATION_REPORT.md, BE-08B_REVIEW_TEST_REPORT.md,
BE-08B_REVIEW_API_EXAMPLES.json and BE-08B_REVIEW_FRONTEND_GUIDE.md. No schema/Migration/API
contract changes, new dependencies, Web implementation, BE-01 import or BE-09 deployment are included.
