# AI-Powered Medical Record Management, Historical Analysis & Retrieval System

A full-stack medical record management, structured extraction, longitudinal analytics, and evidence-cited RAG platform.

> [!NOTE]
> This directory hosts the enhanced Python + FastAPI + PostgreSQL + Qdrant + React/Tailwind/Recharts implementation alongside the original reference repository (`medical-record-rag-main/`).
> **Disclaimer:** This system is for medical record organization, information retrieval, and analytical assistance only. It does not diagnose conditions or prescribe treatments.

## Technology Stack

- **Frontend:** React 18, Vite, Tailwind CSS, React Router, Axios, Recharts
- **Backend:** Python, FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic
- **Databases:** PostgreSQL 16 (structured records, provenance, reviews, chats, audit logs) + Qdrant (vector embeddings with per-user filtering)
- **Document & OCR Pipeline (Phase 3+):** PyMuPDF, OpenCV, Tesseract OCR
- **AI & Analytics (Phase 4–7):** Pandas, Sentence Transformers, configurable LLM provider (`ollama`, `openai`, `gemini`, or `mock`)

## Prerequisites

- **Docker Desktop** (for PostgreSQL 16 and Qdrant)
- **Python 3.11+** (verified on Python 3.14)
- **Node.js 20+** and **npm**
- **Tesseract OCR** (required in Phase 3 for scanned documents; optional in Phase 1)
- **Ollama** (or an OpenAI / Gemini API key configured in `.env` for Phase 3/5 LLM calls)

## Quick Start (Phase 1)

1. **Create your `.env` file** from the template:
   ```bash
   cp .env.example .env
   ```
   Update `JWT_SECRET_KEY` before running in production.

2. **Start PostgreSQL and Qdrant:**
   ```bash
   docker compose up -d
   ```

3. **Set up and run the FastAPI backend:**
   ```bash
   cd backend
   python -m venv .venv
   # Windows PowerShell:
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   alembic upgrade head
   uvicorn app.main:app --reload --port 8000
   ```
   API Docs: `http://localhost:8000/docs`  
   Health Check: `http://localhost:8000/api/v1/health`

4. **Set up and run the React frontend:**
   ```bash
   cd frontend
   npm install
   npm run dev
   ```
   Open `http://localhost:5173`.
