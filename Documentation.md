# SocialHub

> **Team GOLD · CMPUT 404 · D02**  
> A complete documentation on how our App communicates with the files.
> AI assistance disclosure: AI tools (Chatgpt) was used in creating the documentation content but were read and edited by the team.

1. Register /register -> Registration saves a Django User but waits for admins approval.
[auth_views.py](social/auth_views.py#L11-L17)
[auth_forms.py](social/auth_forms.py#L7-L26)

2. Approve User /admin -> Admin controls who may sign in.
[auth_views.py](social/auth_views.py#L18-L32)
[admin.py](social/admin.py#L12)


3. Log in /login; open /stream -> Login uses Django Sessions, the feed only shows permitted entries.
[auth_views.py](social/auth_views.py#L35-L39)
[views.py](feed/views.py#L20-L45)


4. Create a post /entries/new/ -> Form validates the input, entry model stores content and visibility, and saves.
[views.py](social/views.py)
[models.py](social/models.py)
[forms.py](social/forms.py) - add images only PNG/JPEG, title, description/markdown, visibility
[visibility.py](social/visibility.py#84-147)
[access.py](social/access.py#40-82)


5. request, approve, follow back /friends -> mutual accepted follows make friends. pending requests do not count.
[follow_pages.py](social/follow_pages.py#38-87)
[follow_logic.py](social/follow_logic.py)


6. Open Post; like/comment; edit own post -> each action checks ownership or viewing permission before saving.
[views.py](social/views.py#115-169) edit/delete
[views.py](social/views.py#393-447) like/comment
[models.py](social/models.py#216-321) like/comment
[api_views.py](social/api_views.py#214-549)


7. edit profile, show author page /profile -> profile data lives seperately from Django User.
[profile_views.py](social/profile_views.py) 
[models.py](social/models.py#159-213)

------------------------------------------------------------------------

### HOW FILES CONNECT? 
(URL → View → Permission/Logic → Model/Database → HTML or JSON.)

1. Page views/API views -> permissions, templates + CSS, and (serializers->JSON)
2. permissions -> social/models and SQL/DB
3. Templates and Serializers -> Browser/API Client
4. Browser API -> config/urls
5. Config.urls -> back to Page views/API views

------------------------------------------------------------------------

SETUP: [settings.py](config/settings.py)
---> **apps, database, templates, static files, auth redirect**


ROUTING: [urls.py](config/urls.py), 
[urls.py](social/urls.py), [urls.py](feed/urls.py), [social/follow_urls.py](social/follow_urls.py),
---> **Sends each address to its view**


WEB PAGES: [views.py](social/views.py), [views.py](feed/views.py), 
[profile_views.py](social/profile_views.py), 
[follow_pages.py](social/follow_pages.py) 
---> **handles browser requests**


APIs -----> [api_views.py](social/api_views.py), [follow_views.py](social/follow_views.py) 
---> **Return JSON / handle API operations**


DATA ---->  [models.py](social/models.py) 
---> **entry, follow, authorProfile, comment, like**


RULES ----> [visibility.py](social/visibility.py), [access.py](social/access.py), [follow_logic.py](social/follow_logic.py) 
---> **Visibility, authorization, follow state**


APPEARANCE ----> [base.html](templates/base.html), [feed/stream.html](feed/templates/feed/stream.html), static/css 
---> **Shared navbar, pages, and styling**

GITHUB ----> [social/github_sync.py](social/github_sync.py), [social/views.py](social/views.py)	
---> **Imports public GitHub events on author-profile page view**

REMOTE DELIVERY ---->	[social/node_sender.py](social/node_sender.py), [social/inbox_views.py](social/inbox_views.py)	
---> **Sends/receives follow, entry, like, comment objects**

TRUSTED NODES ----->	[social/models.py](social/models.py), [social/admin.py](social/admin.py), [social/node_auth.py](social/node_auth.py), [`social/node_crypto.py`](social/node_crypto.py)	
---> **Stores node connections; checks Basic Auth; encrypts outgoing passwords**

DEPLOYMENT ----> [config/settings.py](config/settings.py), Procfile	
---> **NODE_URL, secret, PostgreSQL on Heroku, SQLite locally, Gunicorn**

**Core models:** `Entry` (UUID, FQID, content, visibility), `Follow` (actor/object FQIDs + state), `AuthorProfile`, `Comment`, `Like`, `Node`, `RemoteInboxItem`. Full URLs (FQIDs) identify authors/entries across nodes.

-------------------------------------------------------------------------

## API conventions

| Symbol | Meaning |
|---|---|
| `BASE` | `https://node.example.com` — your actual node's HTTPS base URL |
| `A` | Author serial `1` (local database user) |
| `B` | Author serial `2` |
| `E` | Entry UUID `11111111-1111-4111-8111-111111111111` |
| `C` | Comment UUID `22222222-2222-4222-8222-222222222222` |
| `L` | Like UUID `33333333-3333-4333-8333-333333333333` |
| `REMOTE` | `https://peer.example.com/api/authors/9` |

- **No trailing slash** in some API paths, **slash** in `/api/authors/` and `/api/authors/1/entries/`. Follow the actual path exactly (see catalog).
- **Web auth:** Django session cookie + CSRF token for POST/PUT/DELETE. **Node inbox auth:** `Authorization: Basic <base64(username:password)>` over HTTPS; examples show placeholders, not secrets.
- API JSON uses `contentType`, `displayName`, `profileImage`, `id` as an FQID. Deleted entries are **soft-deleted** (`visibility=DELETED`).
- Most list APIs use `?page=1&size=10`, responding with `type`, `page_number`, `size`, `count`, and `items` (or `authors` / `comments`) plus optional `src`.
- **Response examples are samples**: generated UUIDs/timestamps depend on the database; values shown below are illustrative. Examples use **abridged valid JSON** when the catalog focuses on a single field.

-------------------------------------------------------------------------

### FEATURE MAP:

1. Accounts: REGISTER -> APPROVE -> LOGIN / LOGOUT

/register/ → [urls.py](config/urls.py) → [`register()`](social/auth_views.py) → [`RegisterForm`](social/auth_forms.py) 
then Django User (is_active=False) → /admin/ approval → [`SocialLoginView`](social/auth_views.py) → /feed/

*Django hashes passwords; unapproved accounts cannot log in*
*to logout - base.html submits POST to /logout/ -> SocialLogoutView*


2. POSTS: CREATE -> VALIDATE -> SAVE -> DISPLAY

/entries/new/ → [`entry_create()`](social/views.py) → 
[`EntryForm`](social/forms.py) → [`Entry`](social/models.py) → [`entry_detail()`](social/views.py) → [detail.html](social/templates/social/detail.html)

*Posts* have UUID IDs, author, content type, timestamps and visibility.

**Edit**: entry_edit() checks ownership; 
**delete**: entry_delete() sets visibility=DELETED (soft-delete).
**Images**: Form encodes PNG/JPEG data -> 
[EntryImageAPIView](social/api_views.py) serves it after authorization.
**Display**: Plain text or Markdown using [content.py](social/content.py); [form.html](social/templates/social/form.html) creates/edits.


3. FOLLOW REQUESTS -> FRIENDS (accepted or rejected)

/friends/ → [follow_page_urls.py](social/follow_page_urls.py) → [follow_pages.py](social/follow_pages.py) → [follow_logic.py](social/follow_logic.py) → [`Follow`](social/models.py)

*A follow becomes effective only after acceptance. Friends need two accepted directions.*

[friends-following.html](social/templates/social/friends-following.html).
API: [follow_urls.py](social/follow_urls.py) → [follow_views.py](social/follow_views.py).


4. FEED -> VISIBILITY CHECK

/feed/ → [`stream()`](feed/views.py) → [`viewer_context()`](social/access.py) → [`can_view_entry()`](social/visibility.py) → [feed/stream.html](feed/templates/feed/stream.html)

*he feed checks visibility server-side, before sending posts to the browser.*

Filters: /feed/?filter=all (permitted posts) and /feed/?filter=following (permitted posts from followed authors).

Follow IDs: [identity.py](social/identity.py) creates URLs; [access.py](social/access.py) converts approved follow URLs to local author IDs.


5. PROFILES

/profile/ → [profile_views.py](social/profile_views.py) → [profile.html](social/templates/social/profile.html).

/authors/<id>/ → [`author_profile()`](social/views.py) → [`AuthorProfile`](social/models.py) → [author_profile.html](social/templates/social/author_profile.html).

Edit profile: /authors/<id>/edit/ → [`AuthorProfileForm`](social/forms.py).


6. LIKES, COMMENTS, AND API

Post detail → [`entry_like()` / `entry_comment()` / `comment_like()`](social/views.py) → [`Like` / `Comment`](social/models.py) → detail page.

API request → [urls.py](social/urls.py) → [api_views.py](social/api_views.py) → [serializers.py](social/serializers.py) → JSON.

*Users must be logged in to interact; entry access is checked first.*

**also supports: author, entry, image, comments, and likes API endpoints**


### Supporting files

| File | Why it exists |
[social/identity.py](social/identity.py) | Builds author / entry URLs and looks up local authors

[social/viewer_context.py](social/viewer_context.py) | Alternate builder for approved-follow viewer context

[social/content.py](social/content.py) | Markdown rendering and image format helpers

[social/templatetags](social/templatetags) | Django template filters for entries and follows

[social/migrations](social/migrations) | Database schema history (not page logic)

[config/wsgi.py](config/wsgi.py) · [Procfile](Procfile) | Web server entry point / deployment command

-------------------------------------------------------------------------

### Visibility

| Post | Stranger's feed | Approved follower's feed | Mutual friend's feed | Direct URL |
|---|:---:|:---:|:---:|---|
| `PUBLIC` | ✅ | ✅ | ✅ | Anyone |
| `UNLISTED` | ❌ | ✅ | ✅ | Anyone with link |
| `FRIENDS` | ❌ | ❌ | ✅ | Mutual friends + author only |
| `DELETED` | ❌ | ❌ | ❌ | **Should be blocked** |



**Where is the data saved?**  
[`social/models.py`](social/models.py); locally SQLite, or `DATABASE_URL` configuration in [settings.py](config/settings.py).

**Where are permissions enforced?**
[`visibility.py`](social/visibility.py) + [`access.py`](social/access.py), called by feed, entry views, and API views.

**How does the frontend reach the backend?**
URL route → Django view → model/form/permission → template extending [`base.html`](templates/base.html) or serialized JSON.

----------------------------------------------------------------------------------------------------------------------------------------------

## API usage notes — when, how, why, and field meanings -----------------------------------------------------------------------

This short guide supplements the **42 one-line endpoint examples below**. Use those lines for the *exact method/path*, and use the relevant group here for *when to call it, fields, permissions, and alternatives*. Examples are illustrative, not live API captures; fields can vary by endpoint, and  routes must be tested before claiming they work. [Updated November 30th - All endpoints have been demonstrated and tested to work.]

**When/why/why not by endpoint group:**

- **Authors (`GET /api/authors/`, `GET /api/authors/1/`)** | Use to discover authors or retrieve one profile | Read-only; do **not** use an author endpoint to retrieve posts | The list is paginated; a detail request identifies one author.

- **Entries (`/api/authors/1/entries/`, `/api/authors/1/entries/<E>`)** | `GET` lists/reads entries, `POST` creates, `PUT` edits, `DELETE` soft-deletes | Use the collection to create and the individual resource to read/change/delete | Do **not** use `POST` to edit or `DELETE` to permanently erase stored history | Owners may write; visibility determines who may read.

- **Images (`.../image`)** | `GET` image bytes only when an authorized viewer needs an entry image | Do **not** treat the response as JSON or bypass entry visibility checks | `Content-Type` is an image MIME type.

- **Comments and likes (`.../comments`, `.../likes`, `.../commented`, `.../liked`)** | `GET` reads existing interactions; `POST` adds a comment or like to an entry/comment | Do **not** use `POST` when simply displaying likes/comments | Parent entry visibility still matters; repeated likes return the existing like.

- **Streams (`/api/authors/1/stream`, `/api/posts/public`, `/feed/`)** | Use the author stream for the viewer's personalized entries, the public API for public local entries, and `/feed/` for browser HTML | Do **not** use the public endpoint for friends-only or unlisted content, or treat `/feed/` as JSON | Some stream functionality is marked.

- **FQID aliases (`/api/entries/<FQID>`, `/api/commented/<FQID>`, `/api/liked/<FQID>`)** | Use when an external client already knows the object's **full URL identifier** rather than a local ID | URL-encode the FQID when used as a path component.

- **Follow relationships (`.../following`, `.../followers`, `.../follow_requests`)** | `GET` lists/tests relationships; `PUT` requests/approves; `DELETE` unfollows/rejects | Do **not** treat a pending follow as accepted friendship | Two approved directions are required for `FRIENDS` entry visibility.

- **Remote inbox (`POST /api/authors/1/inbox`)** | Use **server-to-server** to deliver follow, entry, comment, and like objects | HTTPS plus configured Node HTTP Basic Auth | Do **not** call it from a browser with user credentials or broadcast a public entry to every node; outgoing delivery targets eligible followers.

### Field reference (shared JSON schemas) -----------------------------------------------------------------------

**Request fields — `name | type | example | purpose`:**

- `title` | string | `"Hello"` | Human-readable entry heading on create/edit.

- `description` | string | `"Weekly update"` | Optional brief summary if accepted by the serializer.

- `contentType` | string | `"text/plain"` or `"text/markdown"` | Interprets `content`; images may use supported base64 MIME types.

- `content` | string | `"Hi friends"` | Entry body or encoded image content, depending on `contentType`.

- `visibility` | enum string | `"PUBLIC"`, `"UNLISTED"`, `"FRIENDS"` | Read-access rule; `"DELETED"` represents a soft-deleted stored entry, not an ordinary create choice.

- `comment` | string | `"Great post!"` | Text of a new comment.

- `actor` / `object` | object | `{"id":"https://peer.example.com/api/authors/9"}` | Source and target of a follow activity; nested `id` is a full author URL.

- `id` | URL string | `"https://peer.example.com/api/authors/9/entries/456"` | Globally identifies an inbox object; updates/deletes reuse the same URL.

- `author` | object | `{"type":"author","id":"https://peer.example.com/api/authors/9"}` | Identifies the author of a delivered entry/comment/like.

- `page` / `size` (query, **not JSON**) | positive integer | `1` / `10` | Select page number and requested page size on supporting list endpoints.

**Response fields — `name | type | example | purpose`:**

- `type` | string | `"entry"`, `"entries"`, `"author"`, `"likes"` | Discriminator for the response or resource kind.

- `id` | URL string | `"https://node.example.com/api/authors/1/entries/456"` | Stable object identity for hyperlinks and federation.

- `web` / `page` | URL string | `"https://node.example.com/authors/1/"` | Human-facing page or response page URL (context dependent).

- `host` | URL string | `"https://node.example.com/api/"` | API root for an author’s home node.

- `displayName` | string | `"alice"` | Author name shown to people.

- `github` | URL string | `"https://github.com/alice"` | Linked GitHub profile, when present.

- `profileImage` | URL string or empty string | `""` | Avatar location, if supplied.

- `description` / `title` / `contentType` / `content` / `visibility` | string | `"Hello"` | Entry summary/title/format/body/access rule as described under requests.

- `published` | ISO 8601 datetime string | `"2026-11-15T16:00:00Z"` | Time used for sorting/display.

- `author`, `actor`, `object` | object | `{"type":"author","id":"https://node.example.com/api/authors/1"}` | Embedded resource; apply the author field meanings recursively.

- `items`, `authors`, `comments`, `following`, `followers` | array of objects | `[{"type":"entry","title":"Hello"}]` | Collection entries; each object follows its own resource schema.

- `src` | array of objects | `[{"type":"entry","title":"Hello"}]` | Alternate/source list representation in APIs that include it.

- `page_number` / `size` / `count` | integer | `1` / `10` / `24` | Current page, page size, and result count; verify whether `count` counts all matches or current page in the specific view.

- `comment` / `summary` | string | `"Nice!"` / `"alice likes your entry"` | Comment text or readable like description.

- `detail` | string | `"Entry not found."` | Error/success detail where returned; **not** guaranteed on every endpoint.

- `created` | boolean | `true` | Whether remote inbox delivery inserted (`true`) rather than updated (`false`) an object.

**Nested fields:** author objects can also include `type`, `id`, `host`, `displayName`, `web`, `page`, `github`, `profileImage`, `description`; entry objects may embed an `author`; follow objects embed `actor` and `object`. A `204 No Content` response has **no JSON body**. An image endpoint returns **bytes**, not JSON. Optional or endpoint-specific fields must be compared with the active serializer when testing.

### Pagination, authentication, errors, and extra examples -----------------------------------------------------------------------

- **Pagination** | On supported list endpoints, send `?page=1&size=10`; request page 2 with `?page=2&size=10`. The reply may include `page_number`, `size`, and `count`. Collection endpoints that omit pagination parameters or return `items` without paging metadata should **not** be claimed paginated. Check each route's actual implementation/defaults; the browser `/feed/?filter=all` is not the same as JSON pagination.

- **Authentication** | Browser/API writes use a signed-in session and CSRF protection as implemented; remote inbox requests use configured Node credentials in HTTPS Basic Auth.

- **Failure cases** | `400` invalid payload (where validated) | `401` unauthenticated node | `403` unauthorized action | `404` nonexistent, deleted, or hidden resource | `405` wrong HTTP method | `502` possible remote delivery failure. These are common patterns.

**More concrete examples (in addition to each catalog line):**

```http
GET /api/authors/1/entries/?page=2&size=10 HTTP/1.1
Accept: application/json
```

```json
{"type":"entries","page_number":2,"size":10,"count":12,"items":[{"type":"entry","title":"Older public post","visibility":"PUBLIC"}]}
```

```http
GET /api/authors/2/entries/11111111-1111-4111-8111-111111111111 HTTP/1.1
Accept: application/json
```

```json
{"detail":"Entry not found."}
```

The second example represents a **404** for an inaccessible, deleted, or unknown entry. For `POST /api/authors/1/inbox`, a first delivery can return `201` with `{"created":true}`, while a repeat with the **same object FQID** can return `200` with `{"created":false}`. For `POST .../likes`, a new like can return `201`, while a repeat may return `200`. For visibility, compare the **same** `GET /feed/?filter=all` as guest (`PUBLIC`), approved follower (`PUBLIC` + followed `UNLISTED`), and mutual friend (also `FRIENDS`). See the required-story section for full examples.

----------------------------------------------------------------------------------------------------------------------------------------------

## Required story examples

### #4 — GitHub activity becomes public entries -----------------------------------------------------------------------

**No dedicated GitHub-create REST endpoint exists in this snapshot.** Profile visits trigger `sync_github_activity(author)`: fetch `GET https://api.github.com/users/{username}/events/public`, read up to 10 events, deduplicate by `github_event_id`, save `PUBLIC` entries, and deliver to remote followers.

**Request 1 — Trigger sync through the public profile (HTML):**

```http
GET /authors/1/ HTTP/1.1
Host: node.example.com
Accept: text/html
```

**Example response 1:** `200 OK`, `Content-Type: text/html` (excerpt):

```html
<a href="/authors/1/entries/11111111-1111-4111-8111-111111111111">
  GitHub PushEvent on octocat/Hello-World
</a>
```

**Request 2 — Read the resulting public entry through the author's API:**

```http
GET /api/authors/1/entries/?page=1&size=10 HTTP/1.1
Host: node.example.com
Accept: application/json
```

**Example response 2 — `200 OK` (one example entry, simplified full record):**

```json
{
  "type": "entries", "page_number": 1, "size": 10, "count": 1,
  "items": [
    {
      "type": "entry", "title": "GitHub PushEvent on octocat/Hello-World",
      "id": "https://node.example.com/api/authors/1/entries/11111111-1111-4111-8111-111111111111",
      "web": "https://node.example.com/authors/1/entries/11111111-1111-4111-8111-111111111111",
      "description": "Automated GitHub activity for octocat",
      "contentType": "text/plain", "content": "Pushed to octocat/Hello-World:\n-",
      "author": {
        "type": "author", "id": "https://node.example.com/api/authors/1",
        "host": "https://node.example.com/api/", "displayName": "octocat",
        "web": "https://node.example.com/authors/1/", "page": "https://node.example.com/authors/1/",
        "github": "https://github.com/octocat", "profileImage": "", "description": ""
      },
      "published": "2026-11-15T16:00:00Z", "visibility": "PUBLIC"
    }
  ],
  "src": [
    {
      "type": "entry", "title": "GitHub PushEvent on octocat/Hello-World",
      "id": "https://node.example.com/api/authors/1/entries/11111111-1111-4111-8111-111111111111",
      "web": "https://node.example.com/authors/1/entries/11111111-1111-4111-8111-111111111111",
      "description": "Automated GitHub activity for octocat",
      "contentType": "text/plain", "content": "Pushed to octocat/Hello-World:\n-,
      "author": {
        "type": "author", "id": "https://node.example.com/api/authors/1",
        "host": "https://node.example.com/api/", "displayName": "octocat",
        "web": "https://node.example.com/authors/1/", "page": "https://node.example.com/authors/1/",
        "github": "https://github.com/octocat", "profileImage": "", "description": ""
      },
      "published": "2026-11-15T16:00:00Z", "visibility": "PUBLIC"
    }
  ]
}
```

**Relevant test:** [`social/tests.py`](social/tests.py) → `GitHubSyncTests.test_sync_github_activity_creates_public_entry_and_prevents_duplicate` (mocked GitHub; verifies visibility and no duplicates). This is not a live GitHub/network test.

### #14 — Delete an entry (soft delete) -----------------------------------------------------------------------

**Browser request (author only):**

```http
POST /authors/1/entries/11111111-1111-4111-8111-111111111111/delete/ HTTP/1.1
Host: node.example.com
Cookie: sessionid=<YOUR_SESSION>
X-CSRFToken: <YOUR_CSRF_TOKEN>
```

**Browser response:** `302 Found`, `Location: /feed/`. The database row stays, with `visibility="DELETED"`.

**REST request (author only):**

```http
DELETE /api/authors/1/entries/11111111-1111-4111-8111-111111111111 HTTP/1.1
Host: node.example.com
Cookie: sessionid=<YOUR_SESSION>
X-CSRFToken: <YOUR_CSRF_TOKEN>
```

**REST response:** `204 No Content` — **empty body**. A subsequent GET to the same API path returns `404` with `{"detail":"Entry not found."}`.

**Remote propagation:** `deliver_entry_to_remote_inboxes(entry)` sends the same entry object again with `"visibility":"DELETED"`; remote `RemoteInboxItem` is updated by object FQID.

**Tests:** [`social/test_entry_security.py`](social/test_entry_security.py) (`test_deleted_entry_not_accessible`, `test_other_author_cannot_delete_entry`); [`social/test_node_inbox.py`](social/test_node_inbox.py) (`test_remote_entry_deleted`).

### #17–19 — Stream: all known entries, permitted visibility, current version ---------------------------------------------------------------

**Local browser stream (HTML):**

```http
GET /feed/?filter=all HTTP/1.1
Host: node.example.com
Accept: text/html
```

**Example response:** `200 OK`, HTML excerpt `<article>...Public sample...</article>`. The `feed.views.stream` function shows non-deleted local `Entry` rows permitted by `can_view_entry()`, newest first; `?filter=following` limits to followed local authors.

**Local authenticated stream API**

```http
GET /api/authors/1/stream?page=1&size=10 HTTP/1.1
Host: node.example.com
Cookie: sessionid=<YOUR_SESSION>
Accept: application/json
```

**Intended example response:** `200 OK`:

```json
{
  "type":"entries", "page_number":1, "size":10, "count":1,
  "items":[{"type":"entry", "title":"Newest permitted entry", "visibility":"PUBLIC"}],
  "src":[{"type":"entry", "title":"Newest permitted entry", "visibility":"PUBLIC"}]
}
```

**Current-version behavior:** editing updates an existing `Entry`, rather than creating a second row; remote inbox updates use `update_or_create` on `(recipient, object_fqid)`. The uploaded `feed.views.stream` **does not query `RemoteInboxItem`**. Do not claim received remote entries appear in that feed until the deployed code is verified. [Updated November 30th - our tests verify remote entries appear in the feed]

**Tests:** [`feed/tests.py`](feed/tests.py) covers visible posts, hiding deleted posts, newest-first, updated content, and HTTP.

### #26–28 — Friends, followers and everyone see different entries -----------------------------------------------------------------------

**Audience rules (feed vs direct link):**

- **Everyone / guest** | Feed: `PUBLIC` only | Direct link: `PUBLIC` + `UNLISTED` | `FRIENDS` denied
- **Approved one-way follower** | Feed: `PUBLIC` + followed author’s `UNLISTED` | Direct link: `PUBLIC` + `UNLISTED` | `FRIENDS` denied
- **Mutual approved friends** | Feed: `PUBLIC` + followed author’s `UNLISTED` + `FRIENDS` | Direct links: all three allowed
- **Post author** | Own non-deleted entries: all three | Deleted entries: hidden from ordinary pages and API

**Important:** The browser has `?filter=all` and `?filter=following`; it does **not** have a separate friends-only endpoint. “Friends” means a **relationship**, not a distinct feed URL. The feed query applies permissions to the requesting viewer. Pending/denied follow requests **do not count**.

**Same endpoint, different authenticated viewer:**

```http
GET /feed/?filter=all HTTP/1.1
Host: node.example.com
Cookie: sessionid=<GUEST_OR_FOLLOWER_OR_FRIEND_SESSION>
```

**Example response — guest:** `200 OK`, HTML containing `Public example` but **not** `Unlisted example` or `Friends example`.

**Example response — approved follower:** `200 OK`, HTML containing `Public example` and `Unlisted example`, but **not** `Friends example`.

**Example response — mutual friend:** `200 OK`, HTML containing all three entry titles.

**Direct link permission example:**

```http
GET /api/authors/2/entries/11111111-1111-4111-8111-111111111111 HTTP/1.1
Host: node.example.com
```

If this UUID belongs to a `FRIENDS` entry, stranger gets **`404`** `{"detail":"Entry not found."}`; approved friend gets **`200`** with serialized entry JSON. For an `UNLISTED` entry the same direct request gets `200` even without following.

**Tests:** [`feed/tests.py`](feed/tests.py) (`test_public_post_visible`, `test_follower_can_see_unlisted_post`, `test_friends_can_see_friends_only_post`, `test_non_follower_cannot_see_unlisted_post`, `test_one_way_follower_cannot_see_friends_post`, `test_pending_follower_cannot_see_unlisted_post`) and [`social/test_entry_security.py`](social/test_entry_security.py) (direct link and image access).

----------------------------------------------------------------------------------------------------------------------------------------------

## Stories #26–55 and all Phase 2 stories ----------------------------------------------------------------------

**How to read:** `Story | Expected behavior | Example action/request → example response | Code`. These are **illustrative** outcomes based on our code. `GET /feed/` returns **HTML**, not a JSON object. Where a requirement has no dedicated REST endpoint, the example uses the actual **browser/admin** interaction or an implementation/configuration check; this is labelled. All requests that change a logged-in user's data require the normal session and CSRF protections. The `<E>`, `<C>`, `<REMOTE>`, and other tokens are placeholders defined above.

### Visibility and audience — #26–32 -----------------------------------------------------------------------

- **#26 Friends' stream** | Mutual *approved* follows see `PUBLIC`, `UNLISTED`, `FRIENDS` from that author | `GET /feed/?filter=all` as mutual friend → `200 HTML` with `Public example`, `Unlisted example`, `Friends example` | `feed/views.py`, `social/access.py`, `social/follow_logic.py`

- **#27 Followers' stream** | One-way *approved* follows see `PUBLIC` + `UNLISTED` from that author, **not `FRIENDS`** | `GET /feed/?filter=all` as one-way follower → `200 HTML` with `Public example`, `Unlisted example`; no `Friends example` | `feed/views.py`, `social/visibility.py`

- **#28 Everyone's stream** | Guest or non-follower sees only `PUBLIC` | `GET /feed/?filter=all` as guest → `200 HTML` with `Public example`; no `Unlisted example` or `Friends example` | `feed/views.py`, `social/visibility.py`

- **#29 Public/unlisted link** | Anyone possessing a direct link may open a non-deleted `PUBLIC` or `UNLISTED` entry | `GET /api/authors/2/entries/<E>` (unlisted) → `200 {"type":"entry","visibility":"UNLISTED"}` | `social/api_views.py`, `social/access.py`

- **#30 Friends-only entry/image protection** | Stranger/one-way follower cannot access either content or image, including via a guessed URL | `GET /api/authors/2/entries/<E>/image` for friend-only image as guest → `404` | `social/access.py`, `social/api_views.py`, `social/test_entry_security.py`

- **#31 Deleted entries are admin-only** | Ordinary UI/REST hides deleted entries; node administrator can inspect retained record through **Django Admin**, not the ordinary entry URL | `GET /api/authors/2/entries/<E>` after deletion → `404`; superuser `GET /admin/social/entry/` → admin page with retained record | `social/models.py`, `social/admin.py`; see known issue on deleted website access

- **#32 Author sees own entries** | Author can retrieve all of their **non-deleted** visibility types | `GET /authors/2/entries/` as author 2 → `200 HTML` including their own friends-only entry | `social/access.py`, `social/views.py`


### Sharing — #33–34 -----------------------------------------------------------------------

- **#33 Shareable links** | Reader can copy/open the stable browser URL of a `PUBLIC`/`UNLISTED` post | `GET /authors/2/entries/<E>` from another browser → `200 HTML` for unlisted; friends-only → `404` | `social/views.py`, `social/identity.py`, entry-detail template

- **#34 Browse public posts from everyone** | `/feed/?filter=all` and `/api/posts/public` list permitted public posts known to the node | `GET /api/posts/public` → `200 {"type":"public_stream","items":[{"visibility":"PUBLIC"}]}` | `social/views.py`, `feed/views.py` | **Gap:** uploaded feed uses local `Entry` rows only; remote public inbox entries are not displayed in this snapshot

### Following and friendship — #35–41 -----------------------------------------------------------------------

- **#35 Follow local author** | Creates a **pending** request, not immediate friendship | `POST /friends/follow/2/` as author 1 → `302` back to Friends page; `GET /api/authors/2/follow_requests` as author 2 → `200` with `type:"follow_requests"` and pending request | `social/follow_pages.py`, `social/follow_logic.py`

- **#36 Approve or deny a follower** | Follow target decides whether request is `ACCEPTED` or `REJECTED` | `POST /friends/approve/1/` as author 2 → `302`; alternatively `POST /friends/deny/1/` → `302` | `social/follow_pages.py`, `social/follow_logic.py`

- **#37 Know about follow requests** | Pending requests are listed separately from accepted followers | `GET /api/authors/2/follow_requests` as author 2 → `200 {"type":"follow_requests","items":[{"type":"follow"}]}` | `social/follow_views.py`, `social/follow_logic.py`

- **#38 Unfollow author** | Remove accepted/pending follow; stop receiving their unlisted stream entries | `DELETE /api/authors/1/following/<REMOTE>` as author 1 → `204` empty body if relationship existed | `social/follow_views.py`, `social/follow_logic.py`

- **#39 Become friends** | Both directions must be **approved**; one-way or pending is not enough | After A→B and B→A accepted, `GET /feed/?filter=all` as A → `200 HTML` including B's `FRIENDS` posts | `social/follow_logic.py` `are_friends`, `social/access.py`

- **#40 Unfriend** | Removing either approved follow ends friendship and friends-only access | `POST /friends/unfollow/2/` as A → `302`; reloading B's friends-only direct entry as A → denied (expected `404`) | `social/follow_pages.py`, `social/visibility.py`

- **#41 Know followers/following/friends** | Accepted follower and following sets are stored; friends = intersection of both | `GET /api/authors/1/following` → `200 {"type":"following","following":[...]}`; `GET /api/authors/1/followers` → `200 {"type":"followers","followers":[...]}` | `social/models.py`, `social/follow_logic.py`, `social/follow_views.py`

### Comments and likes — #42–46 -----------------------------------------------------------------------

- **#42 Comment on accessible entry** | Authorized author can create comment on an entry they can read | `POST /api/authors/2/entries/<E>/comments` with `{"comment":"Nice!","contentType":"text/plain"}` → illustrative `201 {"type":"comment","comment":"Nice!"}` | `social/api_views.py`, `social/views.py`

- **#43 Like accessible entry** | Save one like for viewer and entry | `POST /api/authors/2/entries/<E>/likes` → `201 {"type":"like","summary":"..."}` (repeated like may return `200`) | `social/api_views.py`, `social/models.py`

- **#44 Like comment** | Viewer can like an accessible comment | `POST /api/authors/2/entries/<E>/comments/<C>/likes` → illustrative `201 {"type":"like"}` | `social/api_views.py`, `social/views.py`

- **#45 See likes on public entry** | Likes are returned alongside eligible public content | `GET /api/authors/2/entries/<E>/likes` → `200 {"type":"likes","items":[{"type":"like"}]}` | `social/api_views.py`, `social/serializers.py`

- **#46 Friends-only comment visibility** | The comment's author and permitted viewers of the parent friends-only entry should be able to read the comment; strangers must not | `GET /api/authors/2/entries/<E>/comments` as stranger → denied; as authorized friend → illustrative `200 {"type":"comments","comments":[...]}` | `social/api_views.py`, `social/access.py` | **Verify** comment-author exception and remote cases against endpoint tests [Updated November 30th - Tested and Demonstrated during lab to work]

### Node administration, storage, security — #47–55 -----------------------------------------------------------------------

- **#47 Host images locally** | Image entries and CommonMark images served from node-controlled storage | `GET /api/authors/2/entries/<E>/image` → `200 Content-Type: image/png` for an authorized image; otherwise `404` | `social/models.py`, `social/content.py`, `social/api_views.py`

- **#48 Admin manages authors** | Admin can add, update, disable/delete local accounts | **Admin action (not a custom REST API):** superuser opens `GET /admin/auth/user/` → `200 HTML` User administration; performs update in Django Admin | `social/admin.py`, Django auth admin

- **#49 Admin approval of registration** | New registration is inactive until approved | `POST /register/` valid form → `200 HTML` registration-pending page; admin activates User; `POST /login/` then redirects to feed | `social/auth_views.py`, `social/auth_forms.py`, `social/admin.py`

- **#50 RESTful node interface** | Authors, entries, comments, likes, follows, inbox available by HTTP (see catalog below) | `GET /api/authors/2/` → `200 {"type":"author","id":"https://node.example.com/api/authors/2"}` | `social/urls.py`, `social/follow_urls.py`, `social/api_views.py` | **Some catalogued routes need fixes** [Updated November - endpoints return 500 /stream, /commented, /liked]

- **#51 Relational DB / indexing** | SQLite locally; PostgreSQL on Heroku; relational models, foreign keys, uniqueness | **Configuration check, not HTTP:** `python manage.py showmigrations` → shows applied schema; verify `DATABASE_URL` and Postgres in deployment | `config/settings.py`, `social/models.py`

- **#52 No database-array fields** | Use relationship rows for follows/likes/comments rather than array columns | **Schema review, not HTTP:** inspect `Follow` and `Like` model definitions → relational fields / constraints; `RemoteInboxItem.payload` uses JSON and should be reviewed against the no-arrays rule | `social/models.py`

- **#53 Single frontend/backend server** | Django serves HTML and REST from the same host | `GET /feed/` → `200 HTML`; `GET /api/posts/public` on same host → `200 JSON` | `config/urls.py`, `Procfile`

- **#54 Preserve soft-deleted entries** | Deleted post remains in database but disappears from ordinary UI/API | `POST /authors/2/entries/<E>/delete/` as owner → `302`; `GET /api/authors/2/entries/<E>` → `404`; admin can inspect retained row | `social/views.py`, `social/models.py`, `social/admin.py`

- **#55 UI calls only own web server** | Browser should send its API requests to its own Django node, not directly to another team's node | **Browser network check, not HTTP API:** open `/feed/` and DevTools Network; confirm first-party requests for data, while cross-node fetch/delivery occurs server-side | `social/node_sender.py`, `social/follow_pages.py`

### New in Phase 2 — 12 cross-node requirements -----------------------------------------------------------------------

These are **in addition to** Phase 1 #1–55. Node-to-node requests require matching active `Node` records, HTTPS, and HTTP Basic Auth; a public post is sent to eligible **remote followers**, not indiscriminately to every connected node.

- **P2-01 Send new entries to remote followers/friends** | `POST /entries/new/` locally → browser `302`; sender `POST /api/authors/<remote-id>/inbox` → intended `201 {"detail":"Remote object stored.","created":true}` | `social/node_sender.py`, `social/views.py`

- **P2-02 Resend edited entries** | `POST /authors/1/entries/<E>/edit/` → browser `302`; remote inbox receives same `id`, updates stored object → `200 {"created":false}` (illustrative excerpt) | `social/views.py`, `social/inbox_views.py`

- **P2-03 Resend deleted entries** | `POST /authors/1/entries/<E>/delete/` → browser `302`; remote receives same `id` with `visibility:"DELETED"` → remote object updated | `social/node_sender.py`, `social/inbox_views.py`

- **P2-04 Push images to other nodes** | `POST /api/authors/<remote-id>/inbox` with an image entry (content type such as `image/png;base64` and encoded `content`) → illustrative `201 {"detail":"Remote object stored.","created":true}` | `social/node_sender.py`, `social/inbox_views.py` | **Verify** receiving-side image rendering and format [Updated November 30th - Have been tested and demo'ed during lab to work.]

- **P2-05 Follow remote author** | `POST /friends/follow-remote/ remote_url=<REMOTE>` → browser `302`; remote inbox receives `{"type":"follow",...}` → `201 {"detail":"Follow request received."}` | `social/follow_pages.py`, `social/node_sender.py`

- **P2-06 Connect by URL + username + password** | **Admin action:** `GET /admin/social/node/add/` → `200 HTML` form; admin enters URL, incoming/outgoing credentials; record saved | `social/admin.py`, `social/models.py`

- **P2-07 Add remote nodes** | Admin adds another Node via `/admin/social/node/add/` → record available in Node list | `social/admin.py`

- **P2-08 Remove remote nodes / stop sharing** | Admin marks `is_active=False` (or removes a node where referential constraints allow) → future requests blocked | `social/admin.py`, `social/models.py` | **Deleting** Node may be protected by `RemoteInboxItem.sender_node=PROTECT`; disabling is the safer supported path

- **P2-09 Reject untrusted nodes** | `POST /api/authors/1/inbox` without valid node credentials → `401 {"detail":"Valid node authentication required."}` (or authentication-class error) | `social/node_auth.py`, `social/inbox_views.py`

- **P2-10 HTTP Basic node authentication** | `POST /api/authors/1/inbox` with `Authorization: Basic <encoded-user-password>` and valid `entry` payload → `201` created / `200` updated | `social/node_auth.py`, `social/inbox_views.py`

- **P2-11 Disable node interfaces** | Admin marks `Node.is_active=False`; same Basic Auth POST to inbox is rejected (typically `401`) | `social/node_auth.py`, `social/admin.py`

- **P2-12 Full URL identifiers (FQIDs)** | `GET /api/authors/1/` → `200 {"type":"author","id":"https://node.example.com/api/authors/1"}`; cross-node entry has full-URL `id` and remote inbox is keyed by `object_fqid` | `social/identity.py`, `social/models.py`, `social/serializers.py` | FQID-alias read/write routes in catalog are in snapshot

**Phase 2 live connection test:** Configure Node A and Node B credentials in both admins → follow A from B → approve on A → make a **new** public post on A → check the B recipient's `RemoteInboxItem` and feed. A successful inbox delivery alone does **not** prove the remote post renders in `/feed/`

**Fast test commands:**

```powershell
python manage.py test feed.tests social.test_entry_security social.test_follow_api social.test_follow_pages social.test_node_inbox social.test_node_sender social.test_auth -v 2
python manage.py test social.test_documentation_contract -v 2
```

----------------------------------------------------------------------------------------------------------------------------------------------

## API endpoint catalog

**How to read the lines:** each endpoint has a method and path, short purpose, **request example**, and **response example**. `A=1`, `B=2`, `E/C/L` are the UUIDs defined above. The examples use short response **excerpts**. ere the source is known broken, the row says so.

### Authors & entries -----------------------------------------------------------------------

- **GET** `/api/authors/` | List local authors (paginated). | **Request:** `GET /api/authors/?page=1&size=10` | **Response:** `200 {"type":"authors","page_number":1,"size":10,"count":1,"authors":[{"type":"author","displayName":"alice"}]}`

- **GET** `/api/authors/1/` | Read author profile JSON. | **Request:** `GET /api/authors/1/` | **Response:** `200 {"type":"author","id":"https://node.example.com/api/authors/1","displayName":"alice"}`

- **GET** `/api/authors/1/entries/` | List author’s PUBLIC entries, newest first. | **Request:** `GET /api/authors/1/entries/?page=1&size=10` | **Response:** `200 {"type":"entries","page_number":1,"size":10,"count":1,"items":[{"title":"Hello","visibility":"PUBLIC"}],"src":[{"title":"Hello","visibility":"PUBLIC"}]}`

- **POST** `/api/authors/1/entries/` | Author creates entry; sends to remote followers. | **Request:** `POST /api/authors/1/entries/  {"title":"Hello","contentType":"text/plain","content":"Hi","visibility":"PUBLIC"}` | **Response:** `201 {"type":"entry","title":"Hello","visibility":"PUBLIC","id":"https://node.example.com/api/authors/1/entries/<E>"}`

- **GET** `/api/authors/1/entries/<E>` | Get authorized entry; 404 if forbidden/deleted. | **Request:** `GET /api/authors/1/entries/<E>` | **Response:** `200 {"type":"entry","title":"Hello","visibility":"PUBLIC"}; unauthorized FRIENDS: 404 {"detail":"Entry not found."}`

- **PUT** `/api/authors/1/entries/<E>` | Author updates existing entry. | **Request:** `PUT /api/authors/1/entries/<E>  {"title":"Updated"}` | **Response:** `200 {"type":"entry","title":"Updated"}`

- **DELETE** `/api/authors/1/entries/<E>` | Author soft-deletes entry, notifies followers. | **Request:** `DELETE /api/authors/1/entries/<E>` | **Response:** `204 (empty response body)`

- **GET** `/api/authors/1/entries/<E>/image` | Return authorized PNG/JPEG bytes. | **Request:** `GET /api/authors/1/entries/<E>/image` | **Response:** `200 Content-Type: image/png; <binary bytes> (or 404)`

- **GET** `/api/authors/1/entries/<E>/comments` | List visible comments on entry. | **Request:** `GET /api/authors/1/entries/<E>/comments` | **Response:** `200 {"type":"comments","page":"https://node.example.com/.../comments","id":"https://node.example.com/.../comments","comments":[{"type":"comment","comment":"Nice!"}]}`

- **POST** `/api/authors/1/entries/<E>/comments` | Create comment when allowed. | **Request:** `POST /api/authors/1/entries/<E>/comments  {"comment":"Nice!","contentType":"text/markdown"}` | **Response:** `201 {"type":"comment","comment":"Nice!","contentType":"text/markdown"}`

- **GET** `/api/authors/1/entries/<E>/likes` | List entry likes. | **Request:** `GET /api/authors/1/entries/<E>/likes` | **Response:** `200 {"type":"likes","page":"https://node.example.com/.../likes","id":"https://node.example.com/.../likes","items":[{"type":"like","summary":"bob likes your entry"}]}`

- **POST** `/api/authors/1/entries/<E>/likes` | Like entry; idempotent for same author. | **Request:** `POST /api/authors/1/entries/<E>/likes` | **Response:** `201 {"type":"like","summary":"bob likes your entry"} (200 if already liked)`

- **GET** `/api/authors/1/entries/<E>/comments/<C>/likes` | List likes of a comment. | **Request:** `GET /api/authors/1/entries/<E>/comments/<C>/likes` | **Response:** `200 {"type":"likes","items":[{"type":"like","summary":"bob likes your comment"}]}`

- **POST** `/api/authors/1/entries/<E>/comments/<C>/likes` | Like comment; idempotent per author. | **Request:** `POST /api/authors/1/entries/<E>/comments/<C>/likes` | **Response:** `201 {"type":"like","summary":"bob likes your comment"} (200 if already liked)`

### Streams -----------------------------------------------------------------------

- **GET** `/api/authors/1/stream` | Own visibility-filtered author stream (local API). | **Request:** `GET /api/authors/1/stream?page=1&size=10` | **Response:** `Intended 200 {"type":"entries","items":[{"title":"Hello"}],"src":[{"title":"Hello"}]}`

- **GET** `/api/posts/public` | Global local PUBLIC-only stream. | **Request:** `GET /api/posts/public` | **Response:** `200 {"type":"public_stream","items":[{"type":"entry","title":"Hello","visibility":"PUBLIC"}]}`

### Comments & likes -----------------------------------------------------------------------

- **GET** `/api/authors/1/commented` | List visible comments by author. | **Request:** `GET /api/authors/1/commented?page=1` | **Response:** `Intended 200 {"type":"comments","comments":[{"type":"comment","comment":"Nice!"}]}`

- **GET** `/api/authors/1/commented/<C>` | Read single comment by author/UUID. | **Request:** `GET /api/authors/1/commented/<C>` | **Response:** `Intended 200 {"type":"comment","comment":"Nice!"}`

- **GET** `/api/authors/<FQID>/commented` | List comments by URL-identified local author. | **Request:** `GET /api/authors/https%3A%2F%2Fnode.example.com%2Fapi%2Fauthors%2F1/commented` | **Response:** `Intended 200 {"type":"comments","comments":[]}`

- **GET** `/api/commented/<FQID>` | Read comment by full URL ID. | **Request:** `GET /api/commented/https%3A%2F%2Fnode.example.com%2Fapi%2Fauthors%2F1%2Fcommented%2F<C>` | **Response:** `Intended 200 {"type":"comment","comment":"Nice!"}`

- **GET** `/api/authors/1/liked` | List visible likes by author. | **Request:** `GET /api/authors/1/liked?page=1` | **Response:** `Intended 200 {"type":"likes","items":[{"type":"like"}]}`

- **GET** `/api/authors/1/liked/<L>` | Read single like by author/UUID. | **Request:** `GET /api/authors/1/liked/<L>` | **Response:** `Intended 200 {"type":"like","summary":"bob likes your entry"}`

- **GET** `/api/authors/<FQID>/liked` | List likes by URL-identified local author. | **Request:** `GET /api/authors/https%3A%2F%2Fnode.example.com%2Fapi%2Fauthors%2F1/liked` | **Response:** `Intended 200 {"type":"likes","items":[]}`

- **GET** `/api/liked/<FQID>` | Read like by full URL ID. | **Request:** `GET /api/liked/https%3A%2F%2Fnode.example.com%2Fapi%2Fauthors%2F1%2Fliked%2F<L>` | **Response:** `Intended 200 {"type":"like","summary":"bob likes your entry"}`

### FQID entry aliases -----------------------------------------------------------------------

- **GET** `/api/entries/<FQID>` | Read entry using full URL ID. | **Request:** `GET /api/entries/https%3A%2F%2Fnode.example.com%2Fapi%2Fauthors%2F1%2Fentries%2F<E>` | **Response:** `Intended 200 {"type":"entry","title":"Hello"}`

- **PUT** `/api/entries/<FQID>` | Update own entry by full URL ID. | **Request:** `PUT /api/entries/https%3A%2F%2Fnode.example.com%2Fapi%2Fauthors%2F1%2Fentries%2F<E>  {"title":"Changed"}` | **Response:** `Intended 200 {"type":"entry","title":"Changed"}`

- **DELETE** `/api/entries/<FQID>` | Soft-delete own entry by full URL ID. | **Request:** `DELETE /api/entries/https%3A%2F%2Fnode.example.com%2Fapi%2Fauthors%2F1%2Fentries%2F<E>` | **Response:** `Intended 204 (empty)`

- **GET** `/api/entries/<FQID>/image` | Read image by full URL entry ID. | **Request:** `GET /api/entries/https%3A%2F%2Fnode.example.com%2Fapi%2Fauthors%2F1%2Fentries%2F<E>/image` | **Response:** `Intended 200 Content-Type: image/jpeg; <binary>`

- **GET** `/api/entries/<FQID>/comments` | Read comments by full URL entry ID. | **Request:** `GET /api/entries/https%3A%2F%2Fnode.example.com%2Fapi%2Fauthors%2F1%2Fentries%2F<E>/comments` | **Response:** `Intended 200 {"type":"comments","comments":[]} `

- **POST** `/api/entries/<FQID>/comments` | Comment on entry by full URL ID. | **Request:** `POST /api/entries/https%3A%2F%2Fnode.example.com%2Fapi%2Fauthors%2F1%2Fentries%2F<E>/comments  {"comment":"Great"}` | **Response:** `Intended 201 {"type":"comment","comment":"Great"}`

- **GET** `/api/entries/<FQID>/likes` | Read likes by full URL entry ID. | **Request:** `GET /api/entries/https%3A%2F%2Fnode.example.com%2Fapi%2Fauthors%2F1%2Fentries%2F<E>/likes` | **Response:** `Intended 200 {"type":"likes","items":[]} `

- **POST** `/api/entries/<FQID>/likes` | Like entry by full URL ID. | **Request:** `POST /api/entries/https%3A%2F%2Fnode.example.com%2Fapi%2Fauthors%2F1%2Fentries%2F<E>/likes` | **Response:** `Intended 201 {"type":"like"}`

### Following & remote inbox -----------------------------------------------------------------------


- **GET** `/api/authors/1/following` | List authors current author follows (accepted). | **Request:** `GET /api/authors/1/following` | **Response:** `200 {"type":"following","following":[{"type":"author","id":"https://peer.example.com/api/authors/9"}]}`

- **GET** `/api/authors/1/following/<REMOTE>` | Check approved following relationship. | **Request:** `GET /api/authors/1/following/https%3A%2F%2Fpeer.example.com%2Fapi%2Fauthors%2F9` | **Response:** `200 {"type":"author","id":"https://peer.example.com/api/authors/9"} (404 if absent)`

- **PUT** `/api/authors/1/following/<REMOTE>` | Create/send follow request to remote inbox. | **Request:** `PUT /api/authors/1/following/https%3A%2F%2Fpeer.example.com%2Fapi%2Fauthors%2F9` | **Response:** `201 {"type":"follow","actor":{"id":"https://node.example.com/api/authors/1"},"object":{"id":"https://peer.example.com/api/authors/9"}} (502 if delivery fails)`

- **DELETE** `/api/authors/1/following/<REMOTE>` | Unfollow remote/local author. | **Request:** `DELETE /api/authors/1/following/https%3A%2F%2Fpeer.example.com%2Fapi%2Fauthors%2F9` | **Response:** `204 (empty) (404 if not following)`

- **GET** `/api/authors/1/followers` | List approved followers. | **Request:** `GET /api/authors/1/followers` | **Response:** `200 {"type":"followers","followers":[{"type":"author","id":"https://peer.example.com/api/authors/9"}]}`

- **GET** `/api/authors/1/followers/<REMOTE>` | Check if remote user follows local author (node/local auth). | **Request:** `GET /api/authors/1/followers/https%3A%2F%2Fpeer.example.com%2Fapi%2Fauthors%2F9` | **Response:** `200 {"type":"author","id":"https://peer.example.com/api/authors/9"} (404 if not follower)`

- **PUT** `/api/authors/1/followers/<REMOTE>` | Approve a pending follower (owner only). | **Request:** `PUT /api/authors/1/followers/https%3A%2F%2Fpeer.example.com%2Fapi%2Fauthors%2F9` | **Response:** `200 {"type":"author","id":"https://peer.example.com/api/authors/9"}`

- **DELETE** `/api/authors/1/followers/<REMOTE>` | Reject or remove a follower (owner only). | **Request:** `DELETE /api/authors/1/followers/https%3A%2F%2Fpeer.example.com%2Fapi%2Fauthors%2F9` | **Response:** `204 (empty)`

- **GET** `/api/authors/1/follow_requests` | List pending follow requests for logged-in author. | **Request:** `GET /api/authors/1/follow_requests` | **Response:** `200 {"type":"follow_requests","items":[{"type":"follow","actor":{"id":"https://peer.example.com/api/authors/9"}}]}`

- **POST** `/api/authors/1/inbox` | Receive remote follow/entry/comment/like using Basic Auth. | **Request:** `POST /api/authors/1/inbox  {"type":"entry","id":"https://peer.example.com/api/authors/9/entries/456","author":{"id":"https://peer.example.com/api/authors/9"},"contentType":"text/plain","visibility":"PUBLIC"}` | **Response:** `201 {"detail":"Remote object stored.","created":true,"id":"https://peer.example.com/api/authors/9/entries/456"} (200 if updated)`




## Browser page endpoints -----------------------------------------------------------------------

These are **HTML/form** routes (not JSON APIs). Example responses are brief **HTTP status + outcome**; forms use Django session auth and CSRF protection. Every registered first-party browser path in this snapshot is listed below.

- **GET** `/register/` | **Request:** `GET /register/` | **Response:** `200 text/html` registration form | **Code:** [`auth_views.py`](social/auth_views.py)

- **POST** `/register/` | **Request:** `POST /register/ username=alice&email=a%40example.com&password1=...&password2=...` | **Response:** `200 text/html` registration-pending page; new user inactive | **Code:** [`auth_views.py`](social/auth_views.py)

- **GET** `/login/` | **Request:** `GET /login/` | **Response:** `200 text/html` login form | **Code:** [`auth_views.py`](social/auth_views.py)

- **POST** `/login/` | **Request:** `POST /login/ username=alice&password=...` | **Response:** `302 Location: /feed/` if approved and valid | **Code:** [`auth_views.py`](social/auth_views.py)

- **POST** `/logout/` | **Request:** `POST /logout/` | **Response:** `302 Location: /login/` clears session | **Code:** [`auth_views.py`](social/auth_views.py)

- **GET** `/logout/` | **Request:** `GET /logout/` | **Response:** `405 Method Not Allowed` | **Code:** [`auth_views.py`](social/auth_views.py)

- **GET** `/admin/` | **Request:** `GET /admin/` | **Response:** `302` to admin login if not authenticated; `200 HTML` admin site if allowed | **Code:** [`config/urls.py`](config/urls.py)

- **GET** `/entries/new/` | **Request:** `GET /entries/new/` | **Response:** `200 HTML` entry form if authenticated; otherwise login redirect | **Code:** [`views.py`](social/views.py)

- **POST** `/entries/new/` | **Request:** `POST /entries/new/ title=Hello&content=Hi&visibility=PUBLIC` | **Response:** `302` to new entry detail when valid | **Code:** [`views.py`](social/views.py)

- **GET** `/authors/1/entries/<E>` | **Request:** `GET /authors/1/entries/<E>` | **Response:** `200 HTML` entry detail; `404` when unauthorized | **Code:** [`views.py`](social/views.py)

- **GET** `/authors/1/` | **Request:** `GET /authors/1/` | **Response:** `200 HTML` public author profile; GitHub sync may run | **Code:** [`views.py`](social/views.py)

- **GET** `/profile/` | **Request:** `GET /profile/` | **Response:** `200 HTML` own profile (login required) | **Code:** [`profile_views.py`](social/profile_views.py)

- **GET** `/authors/1/edit/` | **Request:** `GET /authors/1/edit/` | **Response:** `200 HTML` profile editor for owner | **Code:** [`views.py`](social/views.py)

- **POST** `/authors/1/edit/` | **Request:** `POST /authors/1/edit/ display_name=Alice` | **Response:** `302` to updated profile on success | **Code:** [`views.py`](social/views.py)

- **GET** `/authors/1/entries/<E>/edit/` | **Request:** `GET /authors/1/entries/<E>/edit/` | **Response:** `200 HTML` prefilled entry form for owner | **Code:** [`views.py`](social/views.py)

- **POST** `/authors/1/entries/<E>/edit/` | **Request:** `POST /authors/1/entries/<E>/edit/ title=Updated&content=Hi` | **Response:** `302` to entry detail; remote re-delivery | **Code:** [`views.py`](social/views.py)

- **GET** `/authors/1/entries/<E>/delete/` | **Request:** `GET /authors/1/entries/<E>/delete/` | **Response:** `200 HTML` delete confirmation for owner | **Code:** [`views.py`](social/views.py)

- **POST** `/authors/1/entries/<E>/delete/` | **Request:** `POST /authors/1/entries/<E>/delete/` | **Response:** `302 Location: /feed/`, soft-deletes | **Code:** [`views.py`](social/views.py)

- **GET** `/authors/1/entries/` | **Request:** `GET /authors/1/entries/?page=1` | **Response:** `200 HTML` visible entries from author | **Code:** [`views.py`](social/views.py)

- **POST** `/authors/1/entries/<E>/like/` | **Request:** `POST /authors/1/entries/<E>/like/` | **Response:** `302` to entry detail, creates like | **Code:** [`views.py`](social/views.py)

- **POST** `/authors/1/entries/<E>/comment/` | **Request:** `POST /authors/1/entries/<E>/comment/ comment=Nice` | **Response:** `302` to entry detail, creates comment | **Code:** [`views.py`](social/views.py)

- **POST** `/authors/1/entries/<E>/comments/<C>/like/` | **Request:** `POST /authors/1/entries/<E>/comments/<C>/like/` | **Response:** `302` to entry detail, likes comment | **Code:** [`views.py`](social/views.py)

- **GET** `/feed/` | **Request:** `GET /feed/?filter=all` | **Response:** `200 HTML` current viewer’s permitted local entries | **Code:** [`feed/views.py`](feed/views.py)

- **GET** `/feed/` | **Request:** `GET /feed/?filter=following` | **Response:** `200 HTML` followed local author entries | **Code:** [`feed/views.py`](feed/views.py)

- **GET** `/friends/` | **Request:** `GET /friends/` | **Response:** `200 HTML` lists following/followers/requests (login required) | **Code:** [`follow_pages.py`](social/follow_pages.py)

- **POST** `/friends/follow/<B>/` | **Request:** `POST /friends/follow/2/` | **Response:** `302` back to friends page; follow becomes pending | **Code:** [`follow_pages.py`](social/follow_pages.py)

- **POST** `/friends/unfollow/<B>/` | **Request:** `POST /friends/unfollow/2/` | **Response:** `302` back to friends page; follow removed | **Code:** [`follow_pages.py`](social/follow_pages.py)

- **POST** `/friends/approve/<B>/` | **Request:** `POST /friends/approve/2/` | **Response:** `302` back to friends page; follow accepted | **Code:** [`follow_pages.py`](social/follow_pages.py)

- **POST** `/friends/deny/<B>/` | **Request:** `POST /friends/deny/2/` | **Response:** `302` back to friends page; request denied | **Code:** [`follow_pages.py`](social/follow_pages.py)

- **POST** `/friends/follow-remote/` | **Request:** `POST /friends/follow-remote/ remote_url=https%3A%2F%2Fpeer.example.com%2Fapi%2Fauthors%2F9` | **Response:** `302` to friends page; success/error message | **Code:** [`follow_pages.py`](social/follow_pages.py)

- **POST** `/friends/respond-remote/` | **Request:** `POST /friends/respond-remote/ actor_fqid=https%3A%2F%2Fpeer.example.com%2Fapi%2Fauthors%2F9&action=approve` | **Response:** `302` back to friends page | **Code:** [`follow_pages.py`](social/follow_pages.py)

- **POST** `/friends/unfollow-remote/` | **Request:** `POST /friends/unfollow-remote/ remote_fqid=https%3A%2F%2Fpeer.example.com%2Fapi%2Fauthors%2F9` | **Response:** `302` to friends page | **Code:** [`follow_pages.py`](social/follow_pages.py)

**Route note:** The uploaded `config/urls.py` does **not** define `/` homepage redirect. `/feed/` is the correct starting page in this snapshot. [Updated November 30th - This had been updated and Demo'ed during our lab to work as expected]

## Phase 2 — Node-to-node flow -----------------------------------------------------------------------

```mermaid
sequenceDiagram
    participant Local as Author on Node A
    participant Sender as node_sender.py
    participant Inbox as Node B /api/authors/{id}/inbox
    participant DB as RemoteInboxItem
    Local->>Sender: Follow or create/edit/delete entry
    Sender->>Inbox: POST JSON + HTTP Basic Auth
    Inbox->>Inbox: Verify active Node, URL ownership, payload
    Inbox->>DB: update_or_create(recipient, object_fqid)
    Inbox-->>Sender: 201 created / 200 updated
```

- **Configure nodes:** `/admin/` → Nodes: URL, incoming username/password, outgoing username/password, `is_active`. See [`social/admin.py`](social/admin.py) and [`social/models.py`](social/models.py).
- **Authenticated delivery:** [`node_sender.py`](social/node_sender.py) sends HTTPS `POST /api/authors/{remote_id}/inbox`. [`node_auth.py`](social/node_auth.py) checks active node's hashed incoming password; [`node_crypto.py`](social/node_crypto.py) protects saved outgoing credentials.
- **Supported inbox objects:** `follow`, `entry`, `comment`, `like`; [`inbox_views.py`](social/inbox_views.py) validates each object’s type and claimed origin.
- **Edits/deletes:** same FQID overwrites `RemoteInboxItem.payload`, including `visibility="DELETED"` on removal.
- **Fanout:** sender finds approved remote followers for `PUBLIC`, `UNLISTED`, `DELETED`, and mutual remote friends for `FRIENDS`. Posting a public entry does **not** broadcast it to every configured node.

**Concrete inbox example (node Basic Auth required):**

```http
POST /api/authors/1/inbox HTTP/1.1
Host: node.example.com
Authorization: Basic <ENCODED_NODE_USERNAME_AND_PASSWORD>
Content-Type: application/json

{
  "type": "entry",
  "id": "https://peer.example.com/api/authors/9/entries/456",
  "author": {"type":"author","id":"https://peer.example.com/api/authors/9"},
  "title":"Hello from another node", "contentType":"text/plain",
  "content":"Hi!", "visibility":"PUBLIC"
}
```

```http
HTTP/1.1 201 Created
Content-Type: application/json

{"detail":"Remote object stored.","created":true,"id":"https://peer.example.com/api/authors/9/entries/456"}
```

**Follow request example:** `POST /api/authors/1/inbox` with `{"type":"follow","actor":{"id":"https://peer.example.com/api/authors/9"},"object":{"id":"https://node.example.com/api/authors/1"}}` → `201 {"detail":"Follow request received.","created":true}`.

### Run existing tests (from project root)

```powershell
python manage.py test social.test_auth feed.tests social.test_entry_security social.test_follow_api social.test_node_sender social.test_node_inbox social.tests -v 2
```

- **#4 GitHub import** | Tests: `social.tests.GitHubSyncTests` | Coverage: Mock public event; new post; duplicate prevention
- **#14 delete** | Tests: `social.test_entry_security`, `social.test_node_inbox` | Coverage: Deleted entry blocked; remote delete update; add API DELETE contract test
- **#17–19 stream** | Tests: feed.tests + social.tests and the stream API test in social/test_node_interop.py | Coverage: local/remote feed filtering, visibility, sorting and stream API
- **#26–28 visibility** | Tests: `feed.tests`, `social.test_entry_security`, `social.test_viewer_context` | Coverage: Public, followers, friends, pending, direct link, images
- **Register/login** | Tests: `social.test_auth` | Coverage: Form validation, admin approval, login/logout, navigation
- **Following** | Tests: `social.test_follow_api`, `social.test_follow_pages` | Coverage: Local requests, approvals, unfriend and remote follow actions
- **Remote inbox** | Tests: `social.test_node_inbox` | Coverage: HTTP Basic Auth, disabled node, follow/entry/like/comment, update/delete
- **Remote sending** | Tests: `social.test_node_sender` | Coverage: Outgoing HTTPS requests, delivery errors, recipients
- **Node admin** | Tests: `social/admin.py` | Coverage: Manually test add/disable Node and credential pairing

**Story #4 — GitHub activity: lifecycle and evidence**

When/why: An author with a configured GitHub handle opens their profile; public events can be imported as PUBLIC entries and shared with eligible remote followers.

GET /authors/1/ HTTP/1.1
Host: node.example.com

An illustrative later read of an imported entry:

GET /api/authors/1/entries/11111111-1111-4111-8111-111111111111 HTTP/1.1
Host: node.example.com
Accept: application/json
{
  "type": "entry",
  "id": "https://node.example.com/api/authors/1/entries/11111111-1111-4111-8111-111111111111",
  "title": "GitHub PushEvent on example/repository",
  "contentType": "text/plain",
  "content": "Public GitHub activity summary",
  "visibility": "PUBLIC"
}
The GitHub synchronization is implemented in [github_sync.py](social/github_sync.py). The sample above illustrates the data shape; production event text varies.

**Story #14 — Soft delete and remote re-delivery**

Use deletion when the post owner removes an entry. The database retains the entry with visibility="DELETED"; clients must not continue showing it. The sender re-delivers the same entry FQID, with visibility="DELETED" and an empty content, to previously reached remote recipients.

DELETE /api/authors/1/entries/11111111-1111-4111-8111-111111111111 HTTP/1.1
Host: node.example.com
Cookie: sessionid=<SESSION>
X-CSRFToken: <TOKEN>
HTTP/1.1 204 No Content

Illustrative node-to-node inbox update:

POST /api/authors/7/inbox HTTP/1.1
Host: peer.example.com
Authorization: Basic <NODE_CREDENTIALS>
Content-Type: application/json
{
  "type": "entry",
  "id": "https://node.example.com/api/authors/1/entries/11111111-1111-4111-8111-111111111111",
  "author": {"type": "author", "id": "https://node.example.com/api/authors/1/"},
  "contentType": "text/plain",
  "content": "",
  "visibility": "DELETED"
}
The abbreviated JSON above demonstrates the relevant deletion fields, not every field returned by EntrySerializer.

**Stories #17–19 — Stream: visibility, ordering, current versions**

- GET /feed/?filter=all: browser HTML combining permitted local and eligible received remote entries in the current source.

- GET /feed/?filter=following: browser HTML restricted to followed authors and permitted content.

- GET /api/authors/1/stream: separate API route in the endpoint catalog; test its response independently rather than treating browser HTML as API JSON.

- On re-delivery with the same entry FQID, [inbox_views.py](social/inbox_views.py) calls RemoteInboxItem.objects.update_or_create(...) for the recipient and object identifier; the feed should use the newest version and suppress DELETED entries.

GET /feed/?filter=following HTTP/1.1
Host: node.example.com
Cookie: sessionid=<SESSION>
HTTP/1.1 200 OK
Content-Type: text/html; charset=utf-8


**Stories #26–28 — Audience and cross-node permissions**

PUBLIC: eligible for public feeds. UNLISTED: available to the author, accepted followers and direct-link viewers according to the configured access rules; not automatically broadcast to every node. FRIENDS: requires mutual accepted follows. DELETED: never displayed. These are authorization categories, not separate API endpoints.

Example checks: create one entry per visibility, view the author stream while signed out, as a one-way follower, and as a mutual friend; repeat between local and remote nodes. Confirm direct entry and image URLs enforce the same visibility checks as the feed.

Cross-node delivery: API examples and field descriptions

-> When: An eligible author publishes, edits, or deletes an entry, or sends an accepted follow/interaction that the recipient must know about. 
-> How: The sending node posts JSON to the recipient's author inbox over HTTPS using its configured outgoing Node HTTP Basic Auth.

Illustrative new public entry:

POST /api/authors/7/inbox HTTP/1.1
Host: peer.example.com
Authorization: Basic <NODE_CREDENTIALS>
Content-Type: application/json
Accept: application/json
{
  "type": "entry",
  "id": "https://node.example.com/api/authors/1/entries/11111111-1111-4111-8111-111111111111",
  "author": {
    "type": "author",
    "id": "https://node.example.com/api/authors/1/",
    "host": "https://node.example.com",
    "displayName": "Example Author"
  },
  "title": "Federation test",
  "description": "Public test entry",
  "contentType": "text/plain",
  "content": "Hello from another node.",
  "visibility": "PUBLIC"
}
HTTP/1.1 201 Created
Content-Type: application/json

{"detail":"Remote object stored.","created":true,"id":"https://node.example.com/api/authors/1/entries/11111111-1111-4111-8111-111111111111"}
This is a minimal explanatory subset of the full outgoing serializer object; the real sender also includes comments, likes, and other serializer fields.

Key fields in the illustrative request:

- type — string, "entry": object kind, used for inbox dispatch.
- id — string (HTTPS URL): globally unique entry FQID; use this to update a previously delivered entry.
- author — object: remote author identity; author.id is the author FQID (string URL); displayName is a display label (string); host identifies the author server (string URL).
- title — string: display heading.
- description — string: short summary, where available.
- contentType — string: rendering format, e.g. "text/plain", "text/markdown" or a supported base64 image type.
- content — string: body, or base64-encoded bytes for embedded image entries.
- visibility — string enumeration, PUBLIC, UNLISTED, FRIENDS, DELETED: determines recipient eligibility and display rules.
Response fields: detail (string, status explanation), created (boolean, whether a new inbox record was created), id (string URL, stored object FQID). A repeat delivery may return HTTP 200 and created: false for an update.

## Missing documentation from previous phase 2
------------------------------------------------------------------------

**#13 — CommonMark entry linking to an image**

User story: Authors can include images in CommonMark entries.

An author creates a new entry at /entries/new/, selects the Markdown/CommonMark content type (text/markdown), and enters the following content. Here the linked image is another public image entry hosted by our node:
# Community meetup

Here is a photo from our event:

![cat](https://group16-user-stories-500e8b8a391d.herokuapp.com/api/authors/5/entries/c5700eed-db8a-45c1-abc2-546ac194b020/image)

[Open the image directly](https://group16-user-stories-500e8b8a391d.herokuapp.com/api/authors/5/entries/c5700eed-db8a-45c1-abc2-546ac194b020/image)

Rendered result: The CommonMark renderer creates an image element referencing the URL, along with a clickable text link. The linked image endpoint returns image bytes, not JSON. A viewer must have permission to retrieve the underlying image entry; a link does not bypass friends-only restrictions.

How it works: [content.py](social/content.py) uses MarkdownIt("commonmark", {"html": False}) and sanitizes rendered HTML with nh3. Rendering and visibility checks are separate: the image's own endpoint is responsible for authorizing access.

API-style example (illustrative):
POST /api/authors/1/entries/ HTTP/1.1
Content-Type: application/json
{
  "title": "Community meetup",
  "contentType": "text/markdown",
  "content": "# Community meetup\n\n![cat](https://group16-user-stories-500e8b8a391d.herokuapp.com/api/authors/5/entries/c5700eed-db8a-45c1-abc2-546ac194b020/image)",
  "visibility": "PUBLIC"
}
The example URL references a known image-entry route; availability and permission must be checked when demonstrating it. The browser form requires a signed-in author; API creation also requires the endpoint's authentication and author permissions.


**P2-12 — Full-URL identifiers**: supported scope and limitations
Supported identifier model. Authors and entries use full URL IDs so author 1 on two different servers does not collide. For example:
{
  "type": "author",
  "id": "https://Bob-socialhub-404-8e2e3d097c02.herokuapp.com/api/authors/1"
}
{
  "type": "entry",
  "id": "https://Bob-socialhub-404-8e2e3d097c02.herokuapp.com/api/authors/1/entries/62674119-be09-4572-80a4-a8cbcbb508a6",
  "title": "New World",
  "visibility": "PUBLIC"
}
These are shortened examples showing identity fields, not full serializer responses.


  Exact issues we are facing [November 30th]: 

  The /api/entries/<FQID>, /api/commented/<FQID>, and /api/liked/<FQID> lookup aliases do not retrieve an arbitrary external resource from another team's server. The entry lookup queries local Entry rows; the comment and like lookups query local Comment/`Like` rows. Remote inbox records are represented separately, not converted automatically into local entry records for those alias lookups. Unknown, off-node or deleted entries return a not-found response rather than acting as a cross-node proxy.

  The FQID occupies one path parameter and is URL-encoded. For a public, non-deleted, locally stored entry with that ID, the expected response is 200 with entry JSON.


## Phase 3 -----------------------------------------------------------------------


Phase 3 introduces no new user stories, but requires existing cross-author stories to work across different teams' nodes

Our designated main Group 16 node is Node 1, group16-user-stories.

Canonical URL policy: Store the HTTPS origin without a trailing slash in Node.url. An author's FQID is usually {origin}/api/authors/{serial}. The sender handles inbox endpoints with or without a final slash; always verify the remote team's actual route.


Architecture and source files
Browser (registration / friends / feed / posts)
    | Django page views and session auth
    v
Entry + Follow models --- visibility / access rules
    |                              ^
    | node_sender.py               | feed/views.py
    v                              | reads RemoteInboxItem
HTTPS + HTTP Basic Auth             |
    |                              |
    v                              |
Remote /api/authors/{serial}/inbox --+-- inbox_views.py
    |                                     validates Node, author and object
    v
RemoteInboxItem / Follow state (other server's PostgreSQL)

Component |	Location | Purpose
- Node credentials and activity flag |	[models.py](social/models.py), [admin.py](social/admin.py) |	Stores trusted node URLs and credentials
- Node authentication	| [node_auth.py](social/node_auth.py), [node_crypto.py](social/node_crypto.py)|	HTTP Basic Auth and encrypted outgoing password handling
- Outgoing requests	| [node_sender.py](social/node_sender.py) |	Author lookup, follower checks, delivery of entries/interactions and status tracking
- Inbound objects	| [inbox_views.py](social/inbox_views.py) |	Receives follows, accepts/rejects, unfollows, entries, comments and likes
- Local and remote feed	| [views.py](feed/views.py) |	Applies audience rules to local Entry and stored remote inbox entries
- Relationship logic	| [follow_logic.py](social/follow_logic.py), [follow_pages.py](social/follow_pages.py) |	Requests, approvals and mutual friendship
- Post formatting/API	| [serializers.py](social/serializers.py), [api_views.py](social/api_views.py) | JSON representations and REST endpoints
- Configuration	| [settings.py](config/settings.py) |	NODE_URL, database, request limits and runtime settings


**Node-to-node configuration**

1. Register the other server at /admin/social/node/ on each side; both must be active.
2. Match each server's outgoing username and password to the recipient's incoming username and password.
3. Make sure NODE_URL identifies each deployment's own HTTPS origin and NODE_ENCRYPTION_KEY remains stable for saved encrypted outgoing credentials.
4. Confirm that author FQIDs use the correct remote host and serial, and that remote authors are real API records.
5. Run migrations independently for each Heroku app whenever its deployed code contains unapplied migrations.
6. Verify both GET /api/authors/{serial}/ and node-authenticated POST /api/authors/{serial}/inbox in both directions.

Example for the previously tested main ↔ Bob link (username identifiers only; passwords intentionally omitted):
Direction	Outgoing username	Receiver's incoming username
Main → Bob	Node_a	Node_a
Bob → Main	Node_c	Node_c


**Message exchange and JSON examples**

*A. Discover a remote author*
When: Before following or interacting with an author on another node. Why: Confirms their FQID and display details rather than assuming a serial.

GET /api/authors/1/ HTTP/1.1
Host: Bob-socialhub-404-8e2e3d097c02.herokuapp.com
Accept: application/json
Example response, shortened to fields relevant here:
{"type":"author","id":"https://Bob-socialhub-404-8e2e3d097c02.herokuapp.com/api/authors/1","host":"https://Bob-socialhub-404-8e2e3d097c02.herokuapp.com","displayName":"Bob-socialhub-404"}

*B. Send a remote follow request*
When: A local author chooses to follow a remote author. How: The UI and follow logic deliver a follow object to the recipient author's inbox with configured Node HTTP Basic Auth. Expected: The recipient may approve or deny; a request does not automatically establish friendship.

POST /api/authors/1/inbox HTTP/1.1
Host: Bob-socialhub-404-8e2e3d097c02.herokuapp.com
Authorization: Basic <REDACTED>
Content-Type: application/json
{
  "type": "follow",
  "actor": {"type": "author", "id": "https://group16-user-stories-500e8b8a391d.herokuapp.com/api/authors/7"},
  "object": {"type": "author", "id": "https://Bob-socialhub-404-8e2e3d097c02.herokuapp.com/api/authors/1"}
}
HTTP/1.1 201 Created
Content-Type: application/json

{"detail":"Follow request received.","created":true}
After approval, both directions are needed for mutual FRIENDS visibility.

*C. Publish and receive an entry*
When: An author creates or updates a post and has eligible remote recipients. How: [deliver_entry_to_remote_inboxes](social/node_sender.py) selects followers or mutual friends according to visibility, serializes the entry and sends it to each target inbox.

POST /api/authors/7/inbox HTTP/1.1
Host: group16-user-stories-500e8b8a391d.herokuapp.com
Authorization: Basic <REDACTED>
Content-Type: application/json
{
  "type": "entry",
  "id": "https://Bob-socialhub-404-8e2e3d097c02.herokuapp.com/api/authors/1/entries/11111111-1111-4111-8111-111111111111",
  "author": {"type":"author","id":"https://Bob-socialhub-404-8e2e3d097c02.herokuapp.com/api/authors/1/"},
  "title": "Cross-node text example",
  "contentType": "text/plain",
  "content": "Hello from Bob node",
  "visibility": "PUBLIC"
}
HTTP/1.1 201 Created
Content-Type: application/json

{"detail":"Remote object stored.","created":true,"id":"https://Bob-socialhub-404-8e2e3d097c02.herokuapp.com/api/authors/1/entries/11111111-1111-4111-8111-111111111111"}


**Response and payload field meanings:**
- type (string) = "entry"; chooses the inbox handler.
- id (HTTPS URL string) = globally unique entry identity, used for idempotent updates.
- author (object) = entry owner; author.id (HTTPS URL string) is a remote author FQID.
- title (string) = post heading; contentType (string) tells the UI how to render content (string).
- visibility (enum string) = PUBLIC, UNLISTED, FRIENDS or DELETED, controlling delivery/display.
- Response detail (string) explains outcome, created (boolean) indicates new or updated stored item, and id (URL string) identifies the stored object.

*D. Delete or edit a remote entry*
Resend the same entry id on edit. On deletion, use visibility: "DELETED" and empty content, targeting previously delivered recipients. On the receiving server, the inbox updates the existing RemoteInboxItem by (recipient, object_fqid) and returns 200 with created: false when appropriate.

{
  "type": "entry",
  "id": "https://Bob-socialhub-404-8e2e3d097c02.herokuapp.com/api/authors/1/entries/11111111-1111-4111-8111-111111111111",
  "author": {"id":"https://Bob-socialhub-404-8e2e3d097c02.herokuapp.com/api/authors/1/"},
  "contentType":"text/plain",
  "visibility":"DELETED",
  "content":""
}

*E. Interaction examples*
social/inbox_views.py accepts comment and like objects alongside entries. Both need a full URL id and an author belonging to the sending node. A comment also needs comment (string) and entry (string FQID); a like needs object (string FQID). These are illustrative minimal fields; see the API reference and serializer for additional fields and type-specific full payloads.

{
  "type":"comment",
  "id":"https://node.example.com/api/authors/1/commented/22222222-2222-4222-8222-222222222222",
  "author":{"id":"https://node.example.com/api/authors/1"},
  "entry":"https://peer.example.com/api/authors/7/entries/11111111-1111-4111-8111-111111111111",
  "comment":"Nice post!",
  "contentType":"text/plain"
}
{
  "type":"like",
  "id":"https://node.example.com/api/authors/1/liked/33333333-3333-4333-8333-333333333333",
  "author":{"id":"https://node.example.com/api/authors/1"},
  "object":"https://peer.example.com/api/authors/7/entries/11111111-1111-4111-8111-111111111111"
}

**Cross-Node User Stories**

- Remote following: Authors can send and receive follow requests across nodes, and approve or deny them.

- Mutual friendship: Two authors who have approved each other's follow requests become friends.

- Entry delivery: Public and unlisted entries are distributed to eligible remote recipients.

- Friends-only visibility: Friends-only entries are restricted to approved mutual friends.

- Entry updates: Edited entries are delivered again using their existing global identifiers.

- Entry deletion: Deletion updates are distributed to relevant remote recipients, removing deleted content from ordinary views.

- Image sharing: Remote recipients can view supported images associated with accessible entries.

- Comments and likes: Authors can interact with entries available to them across nodes.

- Stream integration: Received remote content is displayed according to the author's following relationships and applicable visibility rules.

**Cross-Team Interoperability**

Group 16's primary SocialHub node is hosted at:

Main Node: https://group16-user-stories-500e8b8a391d.herokuapp.com/

For Phase 3, Group 16 has established interoperability with two external teams, Group 1 and Group 6.

External Team Connections

Team | Node URL | Interoperability

Group 1 | https://cmput-404-project-group-1-5bbedbc911ae.herokuapp.com/ | Full interoperability reported

Group 6 | https://peachpuff-zach-404-adc19c0a81b9.herokuapp.com/ | Full interoperability reported


*Group 1 — Cross-node Interactions*

- Group 16 coordinated with Group 1 to verify cross-node interactions.
- The teams reported that their interoperability tests were working successfully.


*Group 6 — Cross-Node Interactions*

- Group 16 also established interoperability with Group 6 using its independently deployed SocialHub node.
- The teams reported that their interoperability tests were working successfully.

**Federation Communication**

All external connections use the project's RESTful federation API, with HTTP Basic Authentication for node-to-node requests.

Cross-node activities are exchanged through the appropriate author's inbox. Entries, follow requests, comments, and likes use full-URL identifiers to distinguish objects belonging to independently deployed nodes.

Interactions on remote entries are delivered to the original entry's hosting node, where their associated comments and likes are maintained.


