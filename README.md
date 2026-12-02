# Saara AI

Saara is a multilingual, voice-first AI companion with a React + TypeScript frontend and a FastAPI backend. The backend supports MongoDB or Supabase, Groq speech and language services, and Edge TTS.

## Requirements

- Python 3.11 or newer
- Node.js and npm
- A running MongoDB instance, or Supabase credentials
- A Groq API key for AI voice conversations

## Backend setup

From the repository root, create the backend environment file:

```powershell
Copy-Item backend\.env.example backend\.env
```

Set `JWT_SECRET_KEY` to a locally generated secret and configure `GROQ_API_KEY`. The example uses MongoDB at `mongodb://localhost:27017`; to use Supabase instead, set `DATABASE_PROVIDER=supabase` and configure `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY`.

Then install and run the backend:

```powershell
Set-Location backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

The API documentation is available at <http://127.0.0.1:8000/docs>.

## Frontend setup

In another terminal:

```powershell
Set-Location frontend
npm install
npm run dev
```

Open <http://localhost:5173>.

## Live2D assets

Live2D Cubism Core and the Haru sample model are not included in this repository. To enable the Live2D avatar locally, obtain and use the necessary Core and model assets under the applicable Live2D agreements. The app expects the Core script at `frontend/public/Core/live2dcubismcore.js` and the model under `frontend/public/Resources/Haru/`. These local files are intentionally ignored by Git.

The included Cubism Framework source contains its own Live2D Open Software License notices. See the [official license](https://www.live2d.com/eula/live2d-open-software-license-agreement_en.html).

## Configuration and security

Backend settings are defined in `backend/app/core/config.py`. Never commit `.env` files, API keys, database credentials, database exports, or personal recordings. The checked-in `backend/.env.example` contains placeholders only.
