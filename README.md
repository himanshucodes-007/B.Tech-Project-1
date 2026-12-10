# AI-Powered Medical Record Management, Historical Analysis & Retrieval System

A full-stack medical record management, OCR & structured extraction, longitudinal health analytics, and evidence-cited Retrieval-Augmented Generation (RAG) platform.

> [!IMPORTANT]
> **Clinical Disclaimer:** This system is designed for medical record organization, information retrieval, and analytical assistance only. It is **not** a medical device and must not be used to independently diagnose conditions or prescribe treatments. Always consult a qualified clinician to interpret laboratory results or medical records.

---

## Key Capabilities & Differentiators

1. **Multi-User Authentication, Data Isolation & Auditability**
   - Email/password registration and login with `bcrypt` password hashing and `PyJWT` access/refresh tokens (`HS256`).
   - Strict row-level isolation per `user_id` across PostgreSQL queries and Qdrant vector searches (`user_id` payload filtering).
   - Explicit read-only document sharing (`document_shares`) and IP-hashed security audit logging (`access_audit_logs`).
2. **Medical Document Management with Page-Level Traceability**
   - Multi-file upload (`PDF`, `PNG`, `JPEG`, `WEBP`) validated strictly by **magic bytes** and size limits, with per-user SHA-256 deduplication.
   - Preserves original files on disk and pre-renders per-page PNG previews (`document_pages`) for direct page-targeted inspection.
3. **Hybrid OCR & Structured Information Extraction**
   - **Digital PDFs:** Extracted natively via **PyMuPDF** with Y-coordinate line and table-column reconstruction.
   - **Scanned PDFs & Images:** Rasterized and preprocessed with **OpenCV** (upscaling, tilt deskewing, bilateral denoising, CLAHE contrast enhancement, adaptive Gaussian thresholding) followed by **Tesseract OCR** with word-level confidence scoring.
   - **Dual Extraction Engine:** Combines a zero-LLM deterministic lab/medication parser with an optional configurable LLM extractor (`ollama`, `openai`, `gemini`, or `mock`) so the platform does not depend solely on LLMs.
4. **Data Validation, Verification Engine & Quote Gate**
   - **Deterministic Quote Gate:** Every extracted claim and every numeric token inside its `source_quote` is verified literally against the original page text before it can be marked `verified`.
   - **Medical Sanity Rules:** Standardizes 37 canonical health parameters (with LOINC codes and aliases), converts compatible units (including HbA1c IFCC `mmol/mol` ↔ NGSP `%` affine offset, glucose `mmol/L` ↔ `mg/dL`, creatinine `umol/L` ↔ `mg/dL`), checks physiological bounds, validates dates/DMY-MDY ambiguity, and cross-checks printed `H`/`L` abnormal flags against reference intervals (`flag_range_mismatch`).
   - **Human-in-the-Loop Review Queue:** Uncertain or unverified extractions are held in `pending_review` (`extraction_reviews`) where users can confirm, edit, or reject values without silently accepting unverified medical facts.
5. **Historical Medical Analytics & Report Comparison (Pandas + Recharts)**
   - **Pandas Analytical Engine:** Aligns validated lab measurements chronologically across reports, computes absolute and percentage changes, normalizes compatible units, detects missing historical measurements, and excludes incompatible units, non-trendable derived tests (`eGFR`), and bound comparators (`<0.01`) with explicit warnings.
   - **Recharts Visualizations:** Interactive line charts (with reference threshold lines), grouped comparison bar charts, date-range/parameter filters, and clickable source links from every measurement straight to the exact document and page number.
6. **Hybrid Query Routing & Evidence-Cited RAG Assistant**
   - **Intelligent Query Router:** Routes structured lookups directly to PostgreSQL SQL, cross-date delta questions to Pandas, medical-history summaries to combined SQL + RAG, and narrative/terminology questions to semantic RAG.
   - **Hybrid Search (Qdrant + PostgreSQL FTS):** Combines `SentenceTransformer` (`BAAI/bge-small-en-v1.5`) cosine vectors in Qdrant with PostgreSQL `tsvector` keyword search (with clinical concept expansion) via Reciprocal Rank Fusion (RRF).
   - **Claim-Scoped Grounding Verifier:** Verifies `[n]` citations, numeric values, and clinical units **per cited sentence/chunk** (preventing cross-chunk number misattribution and unit fabrication), checks query evidence coverage, neutralizes `!!` prompt-injection directives, attaches a DB-read allergy/medication safety footer, and withholds unverified answers while surfacing raw excerpts.

---

## System Architecture

```mermaid
flowchart TB
    subgraph Client["Frontend (React 18 + Vite + Tailwind CSS + Recharts)"]
        Pages["10 Screens: Auth, Dashboard, Documents, Upload,\nDocument Preview, Extracted Data, Analytics, Compare, AI Chat, Settings"]
        Axios["Axios Client (JWT Bearer + Refresh Interceptor)"]
    end

    subgraph API["FastAPI Backend (Python + Pydantic + SQLAlchemy 2.0)"]
        Auth["Auth & Isolation\n(JWT, bcrypt, Audit Logs, Sharing)"]
        DocSvc["Document Service\n(Magic Bytes, SHA-256, Page Previews)"]
        OCRPipe["OCR & Extraction Pipeline\n(PyMuPDF + OpenCV + Tesseract + Deterministic/LLM Extractor)"]
        ValEng["Validation Engine\n(Quote Gate, Unit/Date/Flag Checks, Review Queue)"]
        Analytics["Pandas Analytical Engine\n(Chronology, Comparison Matrix, Abs & % Deltas)"]
        Router["Hybrid Query Router\n(SQL | Pandas | Hybrid Summary | Semantic RAG)"]
        Verifier["Citation & Reliability Layer\n(Per-Claim Number/Unit Verifier, Coverage, Safety Footer)"]
    end

    subgraph Storage["Persistence & AI Providers"]
        PG[("PostgreSQL 16\n13 Normalized Tables + GIN FTS")]
        QD[("Qdrant Vector DB\n384-dim Cosine Vectors + user_id Filter")]
        FS[("Local Storage\nOriginal Files & Page PNG Previews")]
        EMB["Sentence Transformers\n(BAAI/bge-small-en-v1.5)"]
        LLM["Configurable LLM\n(Ollama qwen2.5:7b / OpenAI / Gemini / Mock)"]
    end

    Pages --> Axios --> Auth
    Auth --> DocSvc --> FS
    Auth --> DocSvc --> PG
    DocSvc --> OCRPipe --> ValEng --> PG
    OCRPipe --> EMB --> QD
    Auth --> Router
    Router --> PG
    Router --> Analytics --> PG
    Router --> Verifier --> QD
    Verifier --> LLM
```

### Hybrid Query Routing Flow

```mermaid
flowchart LR
    Q["User Question"] --> R{"Query Router"}
    R -- "Single analyte / meds / allergies" --> SQL["PostgreSQL Structured Lookup\n(Zero LLM, Exact Source Citations)"]
    R -- "Compare reports / delta over time" --> PD["Pandas Analytical Comparison\n(Unit Conversion, Abs & % Change)"]
    R -- "Summarize medical history" --> HYB["Combined SQL Facts + Hybrid RAG"]
    R -- "Narrative / clinical term explanation" --> RAG["Qdrant Dense + Postgres FTS (RRF)"]
    HYB --> LLM["Configurable LLM Synthesis"]
    RAG --> LLM
    LLM --> VER{"Claim-Scoped Verifier\n(Citations + Numbers + Units)"}
    VER -- "Passed" --> OK["Grounded Answer + Clickable Page Citations"]
    VER -- "Failed" --> WH["Withheld Synthesis + Raw Source Excerpts"]
```

---

## Technology Stack & AI Models

| Layer | Technologies / Models |
|---|---|
| **Frontend** | React 18, TypeScript, Vite, Tailwind CSS, React Router v6, Axios, Recharts, Lucide Icons |
| **Backend** | Python 3.11+ (verified on 3.14), FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic, Uvicorn |
| **Databases** | PostgreSQL 16 (structured records, FTS `tsvector`, audit logs) + Qdrant `v1.13.4` (vector embeddings) |
| **Document & OCR** | PyMuPDF (`pymupdf`), OpenCV (`opencv-python-headless`), Tesseract OCR (`pytesseract`), Pillow |
| **Analytics** | Pandas (`pandas`), deterministic unit conversion & chronological comparison engine |
| **AI / Embeddings** | `sentence-transformers` (`BAAI/bge-small-en-v1.5`, 384-dim local), configurable LLM (`gemini` `gemini-3.5-flash-lite` default, `ollama`, `openai`, or `mock`) |

---

## Repository Structure

```text
.
├── .env.example                       # Environment variable template (never commit .env)
├── docker-compose.yml                 # PostgreSQL 16 + Qdrant containers
├── README.md
├── backend/
│   ├── alembic.ini
│   ├── alembic/versions/              # 0001_initial_schema.py (13 tables + indexes)
│   ├── pyproject.toml
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py                    # FastAPI app, CORS, security headers, router mounting
│   │   ├── core/                      # config.py, security.py (JWT/bcrypt), dependencies.py
│   │   ├── db/
│   │   │   ├── session.py             # SQLAlchemy engine & session dependency
│   │   │   ├── seed_parameters.py     # 37 canonical health parameters (LOINC, aliases, bounds)
│   │   │   └── models/                # user.py, document.py, clinical.py, rag.py, audit.py
│   │   ├── schemas/                   # Pydantic request/response schemas
│   │   ├── api/v1/                    # health.py, auth.py, documents.py, records.py, analytics.py, chat.py
│   │   └── services/
│   │       ├── storage.py             # Magic-byte validation, SHA-256, page PNG rendering
│   │       ├── audit.py               # IP-hashed security audit logging
│   │       ├── ocr/                   # pdf_extractor.py, image_preproc.py, tesseract_ocr.py
│   │       ├── extraction/            # deterministic_parser.py, llm_client.py, extractor.py, pipeline.py
│   │       ├── validation/            # quote_gate.py, units.py, dates.py, validator.py
│   │       ├── analytics/             # comparison.py, dashboard.py (Pandas)
│   │       └── rag/                   # chunker.py, embedder.py, qdrant_store.py, indexer.py, retriever.py, router.py, sufficiency.py, verifier.py
│   └── tests/                         # Pytest suite (17 unit & end-to-end tests)
└── frontend/
    ├── package.json
    ├── vite.config.ts
    ├── tailwind.config.js
    └── src/
        ├── App.tsx                    # React Router & protected route wrapper
        ├── api/                       # Axios client + auth, documents, records, analytics, chat APIs
        ├── context/                   # AuthContext.tsx, ToastContext.tsx
        ├── components/                # ProtectedRoute.tsx, SidebarLayout.tsx
        └── pages/                     # AuthPage, DashboardPage, DocumentsPage, UploadPage, DocumentDetailPage, ExtractedDataPage, AnalyticsPage, ComparisonPage, AssistantPage, SettingsPage
```

---

## Database Schema (PostgreSQL)

Initialized via Alembic ([0001_initial_schema.py](backend/alembic/versions/0001_initial_schema.py)):
- **Identity & Security:** `users`, `access_audit_logs`, `document_shares`
- **Documents & Pages:** `medical_documents`, `medical_report_metadata`, `document_pages`
- **Structured Clinical Data:** `health_parameters`, `extracted_medical_records`, `extraction_reviews`
- **RAG & Conversations:** `document_chunks` (with GIN `TSVECTOR` index), `chat_sessions`, `chat_messages`, `source_citations`

---

## Installation & Local Setup

### Prerequisites
1. **Docker Desktop** (for PostgreSQL 16 and Qdrant)
2. **Python 3.11+** (tested on Python 3.14)
3. **Node.js 20+** and **npm**
4. **Tesseract OCR** (required for scanned PDFs and image documents):
   - **Windows:**
     ```powershell
     winget install --id UB-Mannheim.TesseractOCR --accept-package-agreements --accept-source-agreements
     ```
     Default binary path: `C:\Program Files\Tesseract-OCR\tesseract.exe`
   - **Ubuntu/Debian:** `sudo apt-get install tesseract-ocr`
   - **macOS:** `brew install tesseract`
5. **Local LLM via Ollama (Optional, recommended for local synthesis):**
   - Install Ollama and pull a model:
     ```bash
     ollama pull qwen2.5:7b
     ```
   - Or configure `openai`, `gemini`, or `mock` in `.env` (no external API key is needed when using `ollama` or `mock`).

### Step 1: Clone & Configure Environment
```bash
git clone https://github.com/himanshucodes-007/B.Tech-Project-1.git
cd B.Tech-Project-1
cp .env.example .env
```
Edit `.env` to set a secure `JWT_SECRET_KEY` and verify `TESSERACT_CMD` / `LLM_PROVIDER` as needed.

### Step 2: Start PostgreSQL & Qdrant
```bash
docker compose up -d
```

### Step 3: Set Up & Run the FastAPI Backend
**Windows PowerShell:**
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

**macOS / Linux:**
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```
- Swagger API Docs: `http://localhost:8000/docs`
- Health Check: `http://localhost:8000/api/v1/health`

### Step 4: Set Up & Run the React Frontend
In a second terminal:
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173` in your browser.

---

## Switching LLM / Embedding Providers (`.env`)

No API keys are hardcoded anywhere in the repository. Configure providers purely through `.env`:

- **Google Gemini (default):**
  ```env
  LLM_PROVIDER=gemini
  LLM_MODEL=gemini-3.5-flash-lite
  LLM_API_KEY=your_gemini_api_key
  ```
- **Local Ollama:**
  ```env
  LLM_PROVIDER=ollama
  LLM_MODEL=qwen2.5:7b
  LLM_BASE_URL=http://localhost:11434/v1
  LLM_API_KEY=
  ```
- **OpenAI / OpenAI-Compatible APIs:**
  ```env
  LLM_PROVIDER=openai
  LLM_MODEL=gpt-4o-mini
  LLM_BASE_URL=https://api.openai.com/v1
  LLM_API_KEY=your_openai_api_key
  ```
- **Deterministic Offline Mode (`mock`):** Set `LLM_PROVIDER=mock` — deterministic lab extraction, SQL lookups, Pandas analytics, and source-excerpt retrieval continue working without an LLM.

---

## REST API Overview (`/api/v1`)

| Domain | Endpoints |
|---|---|
| **Health** | `GET /health` |
| **Auth & Audit** | `POST /auth/register`, `POST /auth/login`, `POST /auth/refresh`, `GET /auth/me`, `PATCH /auth/me`, `GET /auth/audit-logs` |
| **Documents** | `POST /documents/upload`, `GET /documents`, `GET /documents/{id}`, `GET /documents/{id}/file`, `GET /documents/{id}/pages/{page}/preview`, `POST/GET/DELETE /documents/{id}/share*`, `DELETE /documents/{id}` |
| **Extraction & Review** | `POST /records/documents/{id}/extract`, `GET /records/documents/{id}/pages`, `GET /records`, `GET /records/parameters`, `GET /records/reviews`, `PATCH /records/{id}`, `POST /records/reviews/{id}/resolve` |
| **Analytics & Compare** | `GET /analytics/dashboard`, `GET /analytics/trends`, `GET /analytics/compare` |
| **RAG & Chat** | `POST /rag/documents/{id}/index`, `GET/POST /chat/sessions`, `GET/DELETE /chat/sessions/{id}`, `POST /chat/sessions/{id}/ask` |

---

## Running Tests & Builds

With PostgreSQL and Qdrant running (`docker compose up -d`):

```powershell
# Backend unit & integration tests (17 tests)
cd backend
.\.venv\Scripts\pytest.exe -v

# Frontend TypeScript check & production build
cd frontend
npm run build
```
