# Architecture Overview

## System Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                         Frontend                            │
│  React + TypeScript + Vite + Tailwind CSS + TanStack Query  │
│  - Context API for auth & theme state                       │
│  - Custom hooks + useRouter (URL query params + popstate)   │
│  - Single-page app (conditional views, no react-router)     │
│  - Local-first editor: Yjs + y-indexeddb + Tiptap           │
└──────────────────┬──────────────────────────────────────────┘
                   │ HTTP/JSON + SSE
                   │ HttpOnly Cookie JWT Authentication
┌──────────────────▼──────────────────────────────────────────┐
│                     Backend API                             │
│  FastAPI + Python 3.11+                                     │
│  - RESTful API + SSE streaming (`/api/v0/chat/stream`)      │
│  - HttpOnly dual-token JWT auth + RBAC + slowapi limits     │
│  - Dependency injection pattern (`Depends(...)`)            │
└──────────────────┬──────────────────────────────────────────┘
                   │ Motor (async driver)
                   │ Beanie ODM
┌──────────────────▼──────────────────────────────────────────┐
│                      MongoDB & Redis                        │
│  MongoDB:                                                   │
│  - User documents (credentials, role, preferences)          │
│  - RefreshToken documents (session rotation, TTL index)     │
│  - Journal documents (Tiptap JSON AST, tags, rumination)    │
│  - Tag documents (registry: name, usage_count, color)       │
│  - Chat documents (messages, metadata, linked_entry_id)     │
│  - UserModel documents (baseline, verified patterns)        │
│  - LLMProvider & Feedback documents                         │
│  Redis:                                                     │
│  - Rate limiting backend & JWT/session-family blacklist     │
└─────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────┐
│                   External Services                         │
│  - LiteLLM Router (OpenRouter / Groq / custom providers)    │
│  - Google OAuth 2.0 & Resend (transactional email)          │
│  - Sentry (error monitoring & performance tracing)          │
└─────────────────────────────────────────────────────────────┘
```

## Backend Layers

### 1. API Layer (`api/routes/`)
- Thin route handlers
- Request/response validation
- HTTP status code mapping
- Delegates to facade layer

### 2. Facade Layer (`facade/`)
- Business logic orchestration
- Coordinates multiple repositories
- Enforces domain rules and ownership checks
- Converts lower-level errors to domain exceptions

### 3. Repository Layer (`db/repository.py`)
- Database operations only
- Uses Beanie ODM
- Translates `PyMongoError` to `RepositoryException` via `repository_errors`
- Returns domain documents/models

### 4. Service Layer (`services/`)
- Cross-cutting concerns
- JWT token management
- Password hashing
- LLM API communication

## Frontend Architecture

### Component Structure
```
App (root)
├── LandingPage (when unauthenticated and not in auth flow)
├── AuthContainer (when not authenticated)
│   ├── LoginPage (email/password + Google OAuth)
│   ├── RegisterPage
│   ├── ForgotPasswordPage
│   └── EmailVerificationPage
└── Authenticated App (when logged in)
    ├── Header
    │   └── List button toggles ChatHistorySidebar when in Chat view
    ├── Sidebar (navigation menu)
    └── Main Content
        ├── JournalView (activeView === 'journal')
        │   ├── JournalPage (Tiptap + Yjs editor, tag autocomplete, colored pills)
        │   ├── JournalTimeline (entry cards with search, sort, tag filters, AND/OR toggle)
        │   └── TagManager (modal: browse, rename, delete, color picker, cloud view)
        ├── DiscoveriesView (activeView === 'discoveries')
        │   ├── JourneySection
        │   ├── EmergingSection
        │   └── MomentsSection
        ├── ChatView (always mounted, hidden via CSS when not active)
        │   ├── SSE HTTP POST stream to /api/v0/chat/stream
        │   ├── Message list with Markdown rendering
        │   ├── Message actions (copy, edit, regenerate)
        │   └── ChatHistorySidebar (right overlay)
        ├── SettingsView (activeView === 'settings', includes ActiveSessionsCard)
        ├── AdminView (activeView === 'admin', lazy-loaded; Overview, Users, LLM Providers, Feedback)
        └── FullSurvey (activeView === 'feedback') + ShortSurvey (contextual modal)
```

### State Management
- **Global State**: `AuthContext` (user, login, logout), `ThemeContext` (mode, accent, font style/size)
- **Feature State**: TanStack React Query (`useJournalEntries`, `useTags`) + custom hooks (`useJournalDoc`, `useJournalAutosave`, `useChatStream`, `useRouter`, `useFeedbackTriggers`, `useBackendHealth`, `useBackgroundSync`, `useLlmProviders`)
  - `useChatStream` manages SSE streaming state, `AbortController` cancellation, and chat message state
- **Cookies & Local Storage**: Auth tokens (`access_token`, `refresh_token`) are stored in `HttpOnly` cookies (with a non-`HttpOnly` `session_exists` flag cookie); `localStorage` caches theme preferences (`my-inner-pages-theme`) and the user-scoped offline sync queue (`my-inner-pages-unsynced-journals`)
- **Editor State**: `Y.Doc` per journal entry, persisted to IndexedDB via `y-indexeddb` (local source of truth)

## Data Flow

### Journal Editing Flow
```
Local-first (authoritative):
1. User types → Tiptap Editor → Y.Doc shared types
2. y-indexeddb persists to IndexedDB immediately (local source of truth)
3. Optional: debounced save() → PUT /journals/{id} (best-effort backend sync)

Offline draft:
1. Create fails (offline) → draft-{timestamp} ID generated locally
2. Entry saved to IndexedDB (Y.Doc) + localStorage (sync queue)
3. Background sync (on online/focus/30s polling) → POST /journals → receives real ID
4. URL param swapped → component remounts with real database
```

### Background Sync Flow
```
App.tsx monitors:
- navigator.onLine event
- window focus event
- 30-second polling interval (setInterval) — retries pending syncs periodically

When triggered:
1. Reads unsynced entries from localStorage
2. For draft- entries: POST /journals (create on backend)
3. For existing entries: PUT /journals/{id} (update on backend)
4. On success: dispatch journal:id-migrated event, remove from localStorage
5. On failure: log error, retry on next cycle
```

### Tag Flow
```
Tags follow a hybrid embedded+registry model:

1. **On journal create/update/delete** → JournalFacade syncs Tag registry:
   - Upsert: increment usage_count or create Tag document
   - Remove: decrement usage_count; delete if 0
   - Replace: diff old vs new tags, apply upsert/remove

2. **Tag display**:
   - Timeline: entry cards show up to 2 tags with overflow +N
   - Editor: colored pills with remove button, #hashtag autocomplete
   - Filter panel: toggle buttons with OR/AND mode, colors from registry

3. **Tag management** (TagManager modal):
   - Browse all tags with usage_counts and colors
   - Rename → PUT /tags/{name} (updates registry + all journal documents)
   - Delete → DELETE /tags/{name} (removes registry + pulls from journals)
   - Color → PATCH /tags/{name} { "color": "#e74c3c" }
   - Cloud view: tags sized by usage_count

4. **API endpoints**:
   - GET  /tags?q=&limit=    — prefix search for autocomplete
   - GET  /tags/all          — all tags with usage_count + color
   - PUT  /tags/{name}       — rename tag (updates all journals)
   - PATCH /tags/{name}      — update tag metadata (color)
   - DELETE /tags/{name}     — delete tag (removes from all journals)
```

### Preferences Flow
```
1. User changes setting → ThemeContext setter
2. localStorage updated immediately (instant response)
3. Debounced (400ms) PUT /auth/me/preferences → Backend
4. Backend → Route validates → Facade merges → Repository $set
5. On page load: GET /auth/me returns preferences
6. ThemeContext merges server preferences with local cache
```

### Chat Flow
```
1. User opens Chat view → ChatView mounts
2. User types message → sendMessage() sends POST to /api/v0/chat/stream with credentials ('include') using HttpOnly access_token cookie
3. Server receives request, validates user, loads/creates chat, and streams SSE events (text/event-stream)
4. Server emits context_loaded, ack, and streams LLM tokens (event: token)
5. Stream completes → backend persists assistant message → frontend receives event: done
6. If user clicks "Stop" → AbortController cancels the HTTP POST stream natively
7. Chat list loaded via REST GET /chats for sidebar
8. User can browse history via ChatHistorySidebar (right overlay, REST-backed)
```

## Key Design Patterns

### Dependency Injection (Backend)
```python
# Routes declare dependencies via Depends()
@router.post("/journals")
async def create_journal(
    request: CreateJournalRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    facade: JournalFacade = Depends(get_journal_facade),
):
    # Dependencies automatically injected
    return await facade.create_journal(...)
```

### Database Client Lifecycle (Backend)
- The ASGI `lifespan` owns the `AsyncIOMotorClient` via `database_connection(settings)`, initializes Beanie models via `init_database()`, and closes the client on shutdown (`Depends(get_client)` provides raw client access)
- Asynchronous Beanie / Motor queries scoped by `user_id` at the repository layer

### Context + Hooks (Frontend)
```typescript
// AuthContext provides global auth state
const { user, login, logout } = useAuth();

// Custom hooks encapsulate feature logic
const { entries, addEntry, updateEntry } = useJournalEntries();
```

## Security Model

### Authentication
- Bcrypt password hashing (salt rounds: 12)
- **Dual-Token Architecture**:
  - **Access Token (`access_token`)**: Short-lived (15 min) JWT stored in `HttpOnly` cookie scoped to `/api/v0`
  - **Refresh Token (`refresh_token`)**: Long-lived (30 days) hashed token stored in MongoDB and `HttpOnly` cookie scoped strictly to `/api/v0/auth/refresh`
- **Refresh Token Rotation (RTR)**: Each refresh generates a new refresh token and revokes the old one within the same session `family_id`
- **Reuse Attack Mitigation**: Reusing a revoked refresh token triggers immediate family revocation across all tokens in that session
- **MongoDB TTL Index**: Automatically purges expired session records from the database

### Authorization
- User ID embedded in JWT token
- All journal operations scoped to user
- Repository layer enforces user ownership
- No cross-user data access

### Data Protection
- No sensitive data in logs
- CORS origins configured via `CORS_ALLOWED_ORIGINS` (defaults to `http://localhost:5173`)
- Environment variables for secrets
- MongoDB connection string not exposed

## Scalability Considerations

### Current Scale (MVP)
- Single MongoDB instance + Redis instance
- Stateless FastAPI backend (horizontal scaling ready)
- Static frontend (CDN-ready)
- Suitable for: 100s-1000s users

### Future Scaling
- **Database**: MongoDB sharding by user_id
- **Backend**: Load balancer + multiple instances
- **Caching**: Redis for session/token cache
- **Storage**: S3 for media attachments
- **AI**: Queue system for async reflections

## Technology Choices Rationale

### Why FastAPI?
- Async/await native support
- Automatic OpenAPI documentation
- Built-in validation with Pydantic
- High performance

### Why MongoDB?
- Flexible schema for evolving journal structure
- Native array support (tags)
- Good for document-based data
- Easy aggregation for AI context

### Why Yjs for Editor State?
- CRDT-based conflict resolution (future multi-tab/collaboration)
- Official Tiptap integration via `@tiptap/extension-collaboration`
- Offline-first: persists to IndexedDB via y-indexeddb
- No custom sync protocol needed — Y.Doc is the single source of truth

### Why React without Router?
- Lightweight single-page conditional rendering without heavy router dependencies
- Custom `useRouter` hook synchronizes navigation state with URL query parameters (`?view=...`) and HTML5 `popstate` history events for browser/mobile back-button support and reload preservation
- Single source of truth for navigation state
- Reduced bundle size and faster initial load

### Why uv for Python?
- 10-100x faster than pip
- Better dependency resolution
- Modern lock file format
- Growing adoption

## Development Workflow

### Local Development
```bash
# Run both backend and frontend from repo root
make run

# Or run separately:
# Backend (from backend/)
uv run fastapi dev app/main.py
# Frontend (from frontend/)
npm run dev

# Full-stack Docker (MongoDB, Redis, backend, frontend)
docker compose up
```

### Testing
```bash
# Backend unit/integration/E2E tests (from backend/)
uv run pytest

# Frontend unit tests (from frontend/)
npm test

# Frontend E2E tests with Playwright (from frontend/)
npm run test:e2e
```

### Deployment
```bash
# Local full stack
docker compose up

# Production (VPS via .github/workflows/deploy-vps.yml)
# - Frontend: static Vite bundle served by host nginx from /srv/frontend/current/
# - Backend: blue/green Docker containers behind nginx backend upstream
# - MongoDB: single container via docker compose up -d mongodb --no-build
```
