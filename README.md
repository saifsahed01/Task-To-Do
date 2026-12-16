<div align="center">

# ⚡ AI-Enhanced Task Workspace

**An Obsidian-dark task workspace built with Django, HTMX, Tailwind CSS, and Google Gemini**

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Django](https://img.shields.io/badge/Django-4.x%20%2F%205.x-092E20?style=for-the-badge&logo=django&logoColor=white)](https://www.djangoproject.com/)
[![HTMX](https://img.shields.io/badge/HTMX-1.9-3366CC?style=for-the-badge&logo=htmx&logoColor=white)](https://htmx.org/)
[![Tailwind CSS](https://img.shields.io/badge/Tailwind_CSS-Dark_UI-06B6D4?style=for-the-badge&logo=tailwindcss&logoColor=white)](https://tailwindcss.com/)
[![Gemini SDK](https://img.shields.io/badge/google--genai-SDK-8E75B2?style=for-the-badge&logo=google-gemini&logoColor=white)](https://ai.google.dev/)

[What It Is](#-what-is-this-project) • [Why & Benefits](#-why-this-project--key-benefits) • [How It Works](#-how-it-works) • [Features](#-complete-feature-list) • [Quick Start](#-quick-start) • [Tests](#-running-tests)

</div>

---

## 📌 What Is This Project?

**AI-Enhanced Task Workspace** is a full-stack task management web application built with **Django**, **Tailwind CSS**, **HTMX**, and the **`google-genai` SDK**.

Instead of forcing you to manually fill out every deadline, tag, effort estimate, and priority level—or breaking big goals into steps by hand—it combines **server-rendered Django views**, **instant partial UI updates via HTMX**, and **Gemini-assisted workflows** inside a dark, distraction-free interface.

---

## 💡 Why This Project & Key Benefits

### Why It Exists
Traditional to-do apps are often either **too rigid** (requiring manual form entry for every field and step) or **over-engineered** (requiring a heavy separate SPA frontend and REST API just to toggle a checkbox or update a counter). This workspace keeps data persistence, authentication, and business logic cleanly in Django while giving you reactive UI updates and AI assistance where they actually save time.

### Benefits You Get
* **Faster Task Capture:** Type a rough sentence with a deadline, time estimate, or `#tags` and let smart parsing structure it automatically.
* **Clearer Prioritization:** Score urgency (`1–10`) and importance (`1–10`) so high-impact or time-sensitive work stands out.
* **Less Planning Friction:** Turn vague or large tasks into ordered subtasks with AI, and add or adjust custom subtasks manually whenever needed.
* **Snappy, App-Like Feel Without SPA Bloat:** Toggle task status with HTMX (`outerHTML` card swap + `hx-swap-oob="true"` stats bar refresh) without full-page reloads.
* **Resilient & Safe by Default:** Uses fallback logic when AI is unconfigured/offline, enforces per-user task ownership (`404` on cross-user access), and reads secrets/production flags from environment variables.

---

## ⚙️ How It Works

```mermaid
flowchart LR
    User["User (Browser + HTMX + Tailwind)"]
    Django["Django Views, Forms & Ownership Guards"]
    ORM["Django ORM (SQLite Dev / Postgres Prod)"]
    Gemini["Google Gemini (google-genai SDK)"]

    User -->|"HTTP / HTMX Requests (CSRF + Auth)"| Django
    Django -->|"HTML Cards + hx-swap-oob Stats"| User
    Django <-->|"Read / Write Tasks & Subtasks"| ORM
    Django <-->|"Smart Parse, Priority Score, Decompose, Semantic Search"| Gemini
```

1. **Authenticate & Isolate:** Users sign in with Django authentication; queries and object lookups filter by `request.user` so users only view or mutate their own tasks and subtasks.
2. **Capture & Structure:** You can create tasks standardly or via natural-language smart create, which extracts structured fields and assigns urgency/importance scores.
3. **Score, Decompose & Search:** On the workspace or task detail view, tasks can be scored/re-scored for priority, broken into ordered `Subtask` items (via AI or manual entry), and searched by keyword or semantic intent.
4. **Update Instantly with HTMX:** Toggling a task posts to `task_toggle`, returns the updated `task_card.html` partial, and—when `oob_stats=True`—includes an out-of-band `#stats-bar` fragment (`hx-swap-oob="true"`) so totals, completed counts, pending counts, and progress stay in sync.

---

## ✨ Complete Feature List

### 🤖 AI-Assisted Productivity
* **Natural-Language Smart Create:** Parses freeform task text into structured fields (`title`, `description`, `due_date`, `estimated_minutes`, `tags`) and scores priority.
* **AI Priority Scoring:** Evaluates **urgency (`1–10`)** and **importance (`1–10`)** and derives priority tiers (`Urgent`, `High`, `Medium`, `Low`).
* **AI Subtask Decomposition:** Generates an ordered checklist of actionable subtasks for complex tasks.
* **Semantic Search:** Matches tasks by conceptual intent alongside standard keyword/query filtering.

### ✅ Task & Subtask Management
* **Full Task Lifecycle:** Create, view details, edit, toggle completion, delete, and export tasks to **CSV**.
* **Hybrid Subtask Workflow:** Combine AI-generated subtasks with **manual custom subtask creation** and individual subtask completion toggles.
* **Rich Task Metadata:** Displays priority badges, urgency/importance scores, due dates (with overdue indicators), time estimates, subtask counts, and `#tags`.

### ⚡ Interactive UI & Architecture
* **HTMX Card & Out-of-Band Stats Updates:** Instant task card toggling paired with `hx-swap-oob="true"` updates on `#stats-bar` (Total, Completed, Pending, and completion progress).
* **Obsidian Dark UI:** Styled with Tailwind CSS utilities and responsive layouts across list and detail views.
* **Per-User Access Control:** Enforces task and subtask ownership across all views and actions.
* **Environment-Driven Production Readiness:** Supports `.env` configuration (`python-dotenv`), production security settings (`DEBUG`, `SECRET_KEY`, `ALLOWED_HOSTS`, cookie/HTTPS/HSTS options), and `python manage.py check --deploy`.

---

## 🚀 Quick Start

### 1. Clone & Create Virtual Environment

```powershell
git clone https://github.com/saifsahed01/Task-To-Do.git
cd Task-To-Do
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 2. Install Dependencies

```powershell
pip install -r requirements.txt
```

### 3. Configure `.env`

Create a `.env` file in the project root (`manage.py` directory):

```env
GEMINI_API_KEY=your-gemini-api-key-here
DJANGO_DEBUG=True
```

> **Security Note:** Keep `.env` and `db.sqlite3` in `.gitignore` so API keys, secrets, and local database files are never committed.

### 4. Migrate, Create Superuser & Run

```powershell
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Open `http://127.0.0.1:8000/` in your browser, sign in, and start managing tasks.

---

## 📂 Project Structure

```text
Task-To-Do/
├── manage.py
├── requirements.txt
├── .env                          # Local environment variables (gitignored)
└── tasks/
    ├── models.py                 # Task and Subtask models + priority logic
    ├── views.py                  # CRUD, smart create, AI scoring/decompose, HTMX & CSV views
    ├── urls.py                   # Application URL routes
    ├── tests.py                  # Ownership, AI, manual subtask, search & HTMX tests
    └── templates/tasks/
        ├── task_list.html        # Main workspace dashboard + stats bar
        ├── task_detail.html      # Task details, AI actions, manual & AI subtasks
        └── partials/
            └── task_card.html    # HTMX task card + hx-swap-oob stats fragment
```

---

## 🧪 Running Tests & Deployment Checks

Run the `tasks` test suite (uses mocked AI calls for fast, deterministic execution):

```powershell
python manage.py test tasks -v 2
```

Run Django's deployment check with production environment variables configured:

```powershell
python manage.py check --deploy
```

---
## License

Distributed under the **MIT License**. See [LICENSE](LICENSE) for details.