# Build a URL Shortener with FastAPI (Step-by-Step Guide)

A complete, beginner-friendly guide to building and deploying a **URL Shortener** with FastAPI, SQLAlchemy, JWT Authentication, simple HTML + CSS (**no JavaScript!**), SQLite locally, and **Neon PostgreSQL + Render** in production.

> **How this guide works:** Every package is installed **only at the step where you need it**, and every new concept is explained in plain English right where it appears.

---

## What You're Building

1. **Shorten long URLs** → generates a random 6-character code (e.g. `x9K2mP`).
2. **Redirect & count clicks** → visiting `/x9K2mP` adds `+1` to `clicks` and redirects to the original site.
3. **Simple HTML + CSS web UI** → zero JavaScript, powered by Jinja2 templates and HTML `<form>` tags.
4. **User accounts & ownership** → anyone can shorten a link, but **only the logged-in owner** can update or delete their own links.
5. **REST API + Swagger UI (`/docs`)** → full `GET`, `POST`, `PUT`, `DELETE` endpoints with OAuth2/JWT auth.
6. **Live deployment** → SQLite on your laptop, persistent Neon PostgreSQL on Render.

---

## Phase 1: Project Setup

Create a brand-new folder called `url-shortener` (separate from your learning folders) and open PowerShell inside it.

### 1.1 Create and activate a virtual environment
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```
*(If PowerShell blocks activation, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once and try again.)*

You should see `(.venv)` at the start of your terminal prompt.

### 1.2 Install the starting packages
Only install what you need for Phase 1 & 2 right now:
```powershell
pip install "fastapi[standard]" sqlalchemy jinja2 python-dotenv
pip freeze > requirements.txt
```

### 1.3 Create the folder structure and empty files
```powershell
mkdir app, templates, static
New-Item app\__init__.py, app\main.py, app\database.py, app\models.py, app\schemas.py, .env, .gitignore
```

### 1.4 Add rules to `.gitignore`
Open `.gitignore` and paste this so you never push your virtual environment, secrets, or local database to GitHub:
```text
.venv/
__pycache__/
*.pyc
.env
*.db
```

### 1.5 Write your first route in `app/main.py`
```python
from fastapi import FastAPI

app = FastAPI(title="URL Shortener")


@app.get("/health")
async def health_check():
    return {"status": "ok"}
```

### 1.6 Run the server and test it
```powershell
uvicorn app.main:app --reload
```
Open `http://127.0.0.1:8000/health` in your browser. You should see:
```json
{"status": "ok"}
```

> **Editor tip:** If your editor shows red squigglies under `from fastapi import FastAPI`, press `Ctrl + Shift + P` → **Python: Select Interpreter** → choose `.\.venv\Scripts\python.exe`.

---

## Phase 2: Database, Models & Schemas

We split our database code into 3 focused files:
- **`app/database.py`** — connects FastAPI to the database
- **`app/models.py`** — defines the database table (`urls`)
- **`app/schemas.py`** — validates API input & shapes API output (Pydantic)

### 2.1 Write `app/database.py`
```python
import os

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

# Reads variables from the .env file into your environment
load_dotenv()

# Looks for DATABASE_URL in .env/Render; falls back to local SQLite if not found
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./shortener.db")

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
)

# autocommit=False: changes are only saved when you explicitly call db.commit()
# autoflush=False: prevents SQLAlchemy from sending unfinished changes mid-query
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
```

### 2.2 Write `app/models.py`
Think of a model as designing an Excel table inside SQLite:

```text
Table: "urls"
+----+--------------------+------------+--------+------------+
| id | original_url       | short_code | clicks | created_at |
+----+--------------------+------------+--------+------------+
| 1  | https://python.org | x9K2mP     | 0      | 2026-12-26 |
+----+--------------------+------------+--------+------------+
```

```python
from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, Integer, String

from .database import Base


class URL(Base):
    __tablename__ = "urls"

    # primary_key=True: unique ID for every row (1, 2, 3...)
    # index=True: makes searching by this column faster
    id = Column(Integer, primary_key=True, index=True)

    # nullable=False: this column cannot be empty
    original_url = Column(String, nullable=False)

    # unique=True: no two rows can share the same short_code
    short_code = Column(String, unique=True, index=True, nullable=False)

    # default=0: new links start with 0 clicks automatically
    clicks = Column(Integer, default=0)

    # lambda ensures the current UTC time is captured per row (not at server startup)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
```

### 2.3 Write `app/schemas.py`
Think of schemas as a gatekeeper at your API door—one for **data coming IN** (`URLCreate`), and one for **data going OUT** (`URLInfo`):

```python
from datetime import datetime

from pydantic import BaseModel, ConfigDict, HttpUrl


# Input schema: what the user sends to create a short link
class URLCreate(BaseModel):
    original_url: HttpUrl  # automatically rejects things like "hello" or "123"


# Output schema: what our API sends back
class URLInfo(BaseModel):
    short_code: str
    original_url: str
    clicks: int
    created_at: datetime

    # Tells Pydantic it can read attributes directly from a SQLAlchemy object (e.g. url.short_code)
    model_config = ConfigDict(from_attributes=True)
```

### 2.4 Connect the database in `app/main.py`
Add these lines near the top of `app/main.py` (right before `app = FastAPI(...)`):
```python
from . import models
from .database import engine

models.Base.metadata.create_all(bind=engine)
```
When you save and `uvicorn` reloads, check your project folder—you should see **`shortener.db`** appear automatically!

---

## Phase 3: Core API Routes (MVP)

Now we'll add 3 routes in `app/main.py`:
1. `POST /api/shorten` — create a short link
2. `GET /api/stats/{short_code}` — check click count & info
3. `GET /{short_code}` — redirect to the original URL and count the click

### 3.1 Update imports in `app/main.py`
```python
import secrets
import string

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from . import models, schemas
from .database import engine, get_db
```
*(No new `pip install` needed—`secrets` and `string` are built into Python!)*

### 3.2 Add the short code generator
```python
def generate_short_code(length: int = 6) -> str:
    chars = string.ascii_letters + string.digits  # a-z, A-Z, 0-9
    return "".join(secrets.choice(chars) for _ in range(length))
```

**How this works:**
- **`-> str`** is a return type hint telling you (and your editor) this function returns a string.
- `secrets.choice(chars)` picks 1 random character.
- `for _ in range(length)` repeats that 6 times.
- `"".join(...)` glues those 6 characters together (e.g. `"x9K2mP"`).

### 3.3 Add `POST /api/shorten`, `GET /api/stats/{short_code}`, and `GET /{short_code}`
```python
@app.post("/api/shorten", response_model=schemas.URLInfo, status_code=201)
def create_short_url(payload: schemas.URLCreate, db: Session = Depends(get_db)):
    # Keep generating until we find a code not already in the database
    short_code = generate_short_code()
    while db.query(models.URL).filter(models.URL.short_code == short_code).first():
        short_code = generate_short_code()

    # Create and save the new row (convert HttpUrl to plain str for SQLite)
    db_url = models.URL(
        original_url=str(payload.original_url),
        short_code=short_code,
    )
    db.add(db_url)
    db.commit()
    db.refresh(db_url)
    return db_url


@app.get("/api/stats/{short_code}", response_model=schemas.URLInfo)
def get_url_stats(short_code: str, db: Session = Depends(get_db)):
    db_url = db.query(models.URL).filter(models.URL.short_code == short_code).first()
    if db_url is None:
        raise HTTPException(status_code=404, detail="Short URL not found")
    return db_url


# Always keep /{short_code} at the very bottom so it doesn't catch /health or /api/...
@app.get("/{short_code}")
def redirect_to_url(short_code: str, db: Session = Depends(get_db)):
    db_url = db.query(models.URL).filter(models.URL.short_code == short_code).first()
    if db_url is None:
        raise HTTPException(status_code=404, detail="Short URL not found")

    db_url.clicks += 1
    db.commit()
    return RedirectResponse(url=db_url.original_url, status_code=307)
```

### Quick Q&A to understand the 3 trickiest lines
1. **What is `models.URL.short_code == short_code` comparing?**
   - Left side (`models.URL.short_code`): the **column in the SQLite table**.
   - Right side (`short_code`): your **Python variable** (e.g. `"abc123"`).
   - SQLAlchemy turns it into: `SELECT * FROM urls WHERE short_code = 'abc123' LIMIT 1;`
   - If a row comes back, that code is already taken, so the `while` loop picks a new one!
2. **How do `id`, `clicks`, and `created_at` get filled automatically?**
   - `models.URL(...)` builds the object in Python memory (`id=None`, `clicks=None`).
   - `db.add(db_url)` stages it.
   - `db.commit()` applies the `default` rules from `models.py` and asks SQLite to assign `id`.
   - `db.refresh(db_url)` reloads the saved row back into Python so you get all the auto-filled values!
3. **Why `status_code=307` on `RedirectResponse`?**
   - It's a temporary redirect, so the browser asks your backend **every time** instead of caching the redirect—meaning every single click gets counted!

### Test Phase 3
1. Open `http://127.0.0.1:8000/docs`.
2. Expand **`POST /api/shorten`** → click **Try it out** → **Execute** with `{"original_url": "https://www.python.org"}`.
3. Copy the 6-character `short_code` from the **`201` Server response** *(case-sensitive, no quotes!)*.
4. Open `http://127.0.0.1:8000/<your_short_code>` in a new tab—it should jump straight to `python.org`!
5. Run **`GET /api/stats/{short_code}`** in `/docs`—`clicks` should now be `1`.

---

## Phase 4: HTML + CSS Web Page (Zero JavaScript!)

Now let's give visitors a clean webpage at `/` using **Jinja2 templates** and normal HTML `<form>` tags.

### 4.1 Install `python-multipart` (needed to read HTML `<form>` data)
```powershell
pip install python-multipart
pip freeze > requirements.txt
```

### 4.2 Create the template and CSS files
```powershell
New-Item templates\index.html, static\style.css
```

### 4.3 Add a basic `templates/index.html`
```html
<!DOCTYPE html>
<html>
<head>
    <title>URL Shortener</title>
    <link rel="stylesheet" href="/static/style.css">
</head>
<body>

    <div class="navbar">
        <h1>URL Shortener</h1>
    </div>

    <div class="container">
        <div class="card">
            <h2>Paste a long URL</h2>

            <form action="/shorten" method="post" class="shorten-form">
                <input type="url" name="original_url" placeholder="https://example.com" required>
                <button type="submit">Shorten</button>
            </form>

            {% if short_url %}
            <div class="result-box">
                <p>Short link: <a href="{{ short_url }}" target="_blank">{{ short_url }}</a></p>
            </div>
            {% endif %}

            {% if error %}
            <p class="error-box">{{ error }}</p>
            {% endif %}
        </div>
    </div>

</body>
</html>
```

*(The only 2 Jinja2 things here are `{{ variable }}` to display Python values and `{% if ... %} ... {% endif %}` / `{% for ... %} ... {% endfor %}` for simple logic.)*

### 4.4 Add styles to `static/style.css`
```css
* { box-sizing: border-box; margin: 0; padding: 0; }

body {
    font-family: system-ui, -apple-system, sans-serif;
    background: #f4f6f9;
    color: #1f2937;
    line-height: 1.5;
}

.navbar {
    background: #111827;
    color: white;
    padding: 1rem 2rem;
    display: flex;
    justify-content: space-between;
    align-items: center;
}

.navbar h1 { font-size: 1.25rem; }
.brand { color: white; text-decoration: none; }
.nav-links { display: flex; align-items: center; gap: 1rem; }
.docs-link { color: #93c5fd; text-decoration: none; font-weight: 500; }
.docs-link:hover { text-decoration: underline; }
.nav-user { color: #d1d5db; font-size: 0.9rem; }
.inline-form { display: inline; }

.nav-btn {
    padding: 0.3rem 0.7rem;
    background: #374151;
    color: white;
    border: none;
    border-radius: 5px;
    cursor: pointer;
}

.container {
    max-width: 900px;
    margin: 2rem auto;
    padding: 0 1rem;
    display: flex;
    flex-direction: column;
    gap: 1.5rem;
}

.card {
    background: white;
    padding: 1.5rem;
    border-radius: 10px;
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.06);
}

.card h2 { font-size: 1.1rem; margin-bottom: 1rem; }
.shorten-form { display: flex; gap: 0.75rem; }

.shorten-form input {
    flex: 1;
    padding: 0.65rem 0.9rem;
    border: 1px solid #d1d5db;
    border-radius: 6px;
    font-size: 0.95rem;
}

.shorten-form button {
    padding: 0.65rem 1.25rem;
    background: #2563eb;
    color: white;
    border: none;
    border-radius: 6px;
    font-weight: 600;
    cursor: pointer;
}

.result-box {
    margin-top: 1rem;
    padding: 0.85rem 1rem;
    background: #ecfdf5;
    border: 1px solid #a7f3d0;
    border-radius: 6px;
}

.result-box a { color: #047857; font-weight: 600; word-break: break-all; }
.error-box { margin-top: 1rem; color: #b91c1c; font-weight: 500; }

table { width: 100%; border-collapse: collapse; }
th, td {
    text-align: left;
    padding: 0.65rem 0.5rem;
    border-bottom: 1px solid #e5e7eb;
    font-size: 0.92rem;
}
th { color: #6b7280; font-weight: 600; }
td a { color: #2563eb; text-decoration: none; font-weight: 500; }
.muted { color: #6b7280; }

.edit-form { display: flex; gap: 0.4rem; }
.edit-form input {
    flex: 1;
    min-width: 180px;
    padding: 0.35rem 0.5rem;
    border: 1px solid #d1d5db;
    border-radius: 5px;
    font-size: 0.85rem;
}

.update-btn, .delete-btn {
    padding: 0.35rem 0.65rem;
    color: white;
    border: none;
    border-radius: 5px;
    font-size: 0.82rem;
    cursor: pointer;
}
.update-btn { background: #2563eb; }
.delete-btn { background: #dc2626; }

.auth-card { max-width: 420px; width: 100%; margin: 2rem auto; }
.auth-form { display: flex; flex-direction: column; gap: 0.75rem; margin-top: 0.5rem; }
.auth-form input {
    padding: 0.65rem 0.9rem;
    border: 1px solid #d1d5db;
    border-radius: 6px;
    font-size: 0.95rem;
}
.auth-form button {
    padding: 0.65rem;
    background: #2563eb;
    color: white;
    border: none;
    border-radius: 6px;
    font-weight: 600;
    cursor: pointer;
}
.auth-switch { margin-top: 1rem; font-size: 0.9rem; }
```

### 4.5 Connect `static/` and `templates/` in `app/main.py`
Add these imports:
```python
from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
```
And right below `app = FastAPI(title="URL Shortener")`:
```python
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")
```

---

## Phase 5: User Auth & Ownership (Safe Update & Delete!)

**Why we do this:** Real account-based URL shorteners (like Bitly) allow **Update** and **Delete**, *only for the owner of the link*. Without login, anyone could hijack or delete someone else's links.

Also, HTML `<form>` tags only support `GET` and `POST` (not `PUT`/`DELETE` without JavaScript), so we use:

| Action | REST API route (for `/docs`) | HTML Form route (no JS!) |
| :--- | :--- | :--- |
| **Create** | `POST /api/shorten` | `POST /shorten` |
| **Read** | `GET /api/stats/{short_code}` | `GET /` (My Links) |
| **Update** | `PUT /api/urls/{short_code}` | `POST /update/{short_code}` |
| **Delete** | `DELETE /api/urls/{short_code}` | `POST /delete/{short_code}` |

### 5.1 Install auth packages (only needed now!)
```powershell
pip install "python-jose[cryptography]" "passlib[bcrypt]" "bcrypt==4.0.1"
pip freeze > requirements.txt
```
*(Pinning `bcrypt==4.0.1` avoids a known version bug with `passlib`.)*

### 5.2 Add `SECRET_KEY` to `.env`
```text
SECRET_KEY=change-this-to-a-long-random-secret-key-12345
```

### 5.3 Update `app/models.py` (add `User` table + `owner_id`)
```python
from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from .database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)

    urls = relationship("URL", back_populates="owner")


class URL(Base):
    __tablename__ = "urls"

    id = Column(Integer, primary_key=True, index=True)
    original_url = Column(String, nullable=False)
    short_code = Column(String, unique=True, index=True, nullable=False)
    clicks = Column(Integer, default=0)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    # nullable=True so anonymous visitors can still shorten links
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    owner = relationship("User", back_populates="urls")

    # Guest links expire after 7 days; logged-in users' links have expires_at=None (never expire)
    expires_at = Column(DateTime, index=True, nullable=True)
```

> **Important:** Stop the server (`Ctrl + C`) and delete the old `shortener.db` so SQLite recreates the tables with the new `owner_id` column:
> ```powershell
> Remove-Item shortener.db -ErrorAction SilentlyContinue
> ```
> Otherwise you'll get: `OperationalError: no such column: urls.owner_id`.

### 5.4 Add new schemas to `app/schemas.py`
Add `URLUpdate`, `UserCreate`, and `UserInfo` (never return `hashed_password`!):
```python
class URLUpdate(BaseModel):
    original_url: HttpUrl


class UserCreate(BaseModel):
    username: str
    password: str


class UserInfo(BaseModel):
    id: int
    username: str

    model_config = ConfigDict(from_attributes=True)
```

### 5.5 Create `app/auth.py`
```powershell
New-Item app\auth.py
```
Paste:
```python
import os
from datetime import datetime, timedelta, timezone

from dotenv import load_dotenv
from fastapi import Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from . import models
from .database import get_db

load_dotenv()

SECRET_KEY = os.getenv("SECRET_KEY", "change-this-secret-key-in-production")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/login")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def create_token(data: dict) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def get_user_from_token(token: str, db: Session):
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username = payload.get("sub")
        if not isinstance(username, str):
            return None
    except JWTError:
        return None
    return db.query(models.User).filter(models.User.username == username).first()


# For HTML pages (reads JWT from httponly browser cookie)
def get_current_user_optional(request: Request, db: Session = Depends(get_db)):
    token = request.cookies.get("access_token")
    if not token:
        return None
    return get_user_from_token(token, db)


# For /docs REST API routes (reads JWT from Authorization header)
def get_current_user_api(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
):
    user = get_user_from_token(token, db)
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return user
```

### 5.6 Create `templates/login.html` and `templates/register.html`
```powershell
New-Item templates\login.html, templates\register.html
```

**`templates/login.html`:**
```html
<!DOCTYPE html>
<html>
<head>
    <title>Login - URL Shortener</title>
    <link rel="stylesheet" href="/static/style.css">
</head>
<body>
    <div class="navbar">
        <h1><a href="/" class="brand">URL Shortener</a></h1>
        <div class="nav-links">
            <a href="/" class="docs-link">Home</a>
            <a href="/register" class="docs-link">Register</a>
        </div>
    </div>
    <div class="container">
        <div class="card auth-card">
            <h2>Login</h2>
            {% if error %}<p class="error-box">{{ error }}</p>{% endif %}
            <form action="/login" method="post" class="auth-form">
                <input type="text" name="username" placeholder="Username" required>
                <input type="password" name="password" placeholder="Password" required>
                <button type="submit">Login</button>
            </form>
            <p class="muted auth-switch">Don't have an account? <a href="/register">Register here</a></p>
        </div>
    </div>
</body>
</html>
```

**`templates/register.html`:**
```html
<!DOCTYPE html>
<html>
<head>
    <title>Register - URL Shortener</title>
    <link rel="stylesheet" href="/static/style.css">
</head>
<body>
    <div class="navbar">
        <h1><a href="/" class="brand">URL Shortener</a></h1>
        <div class="nav-links">
            <a href="/" class="docs-link">Home</a>
            <a href="/login" class="docs-link">Login</a>
        </div>
    </div>
    <div class="container">
        <div class="card auth-card">
            <h2>Create an Account</h2>
            {% if error %}<p class="error-box">{{ error }}</p>{% endif %}
            <form action="/register" method="post" class="auth-form">
                <input type="text" name="username" placeholder="Choose a username" required>
                <input type="password" name="password" placeholder="Choose a password" required>
                <button type="submit">Register</button>
            </form>
            <p class="muted auth-switch">Already have an account? <a href="/login">Login here</a></p>
        </div>
    </div>
</body>
</html>
```

### 5.7 Update `templates/index.html` (with Login/Logout + My Links table)
```html
<!DOCTYPE html>
<html>
<head>
    <title>URL Shortener</title>
    <link rel="stylesheet" href="/static/style.css">
</head>
<body>
    <div class="navbar">
        <h1><a href="/" class="brand">URL Shortener</a></h1>
        <div class="nav-links">
            {% if user %}
                <span class="nav-user">Hi, {{ user.username }}</span>
                <form action="/logout" method="post" class="inline-form">
                    <button type="submit" class="nav-btn">Logout</button>
                </form>
            {% else %}
                <a href="/login" class="docs-link">Login</a>
                <a href="/register" class="docs-link">Register</a>
            {% endif %}
        </div>
    </div>

    <div class="container">
        <div class="card">
            <h2>Paste a long URL</h2>
            <form action="/shorten" method="post" class="shorten-form">
                <input type="url" name="original_url" placeholder="https://example.com" required>
                <button type="submit">Shorten</button>
            </form>

            {% if short_url %}
            <div class="result-box">
                <p>Short link: <a href="{{ short_url }}" target="_blank">{{ short_url }}</a></p>
            </div>
            {% endif %}

            {% if error %}
            <p class="error-box">{{ error }}</p>
            {% endif %}
        </div>

        <div class="card">
            <h2>My Links</h2>
            {% if not user %}
                <p class="muted"><a href="/login">Login</a> or <a href="/register">Register</a> to save, edit, and delete your own links.</p>
            {% elif urls %}
            <table>
                <tr>
                    <th>Short Link</th>
                    <th>Original URL</th>
                    <th>Clicks</th>
                    <th>Delete</th>
                </tr>
                {% for item in urls %}
                <tr>
                    <td><a href="/{{ item.short_code }}" target="_blank">/{{ item.short_code }}</a></td>
                    <td>
                        <form action="/update/{{ item.short_code }}" method="post" class="edit-form">
                            <input type="url" name="original_url" value="{{ item.original_url }}" required>
                            <button type="submit" class="update-btn">Update</button>
                        </form>
                    </td>
                    <td>{{ item.clicks }}</td>
                    <td>
                        <form action="/delete/{{ item.short_code }}" method="post">
                            <button type="submit" class="delete-btn">Delete</button>
                        </form>
                    </td>
                </tr>
                {% endfor %}
            </table>
            {% else %}
                <p class="muted">You haven't created any links yet.</p>
            {% endif %}
        </div>
    </div>
</body>
</html>
```

### 5.8 Final `app/main.py`
Replace `app/main.py` with the complete version containing:
- Reusable helper `create_unique_code()`
- HTML pages (`/`, `/shorten`, `/register`, `/login`, `/logout`, `/update/{short_code}`, `/delete/{short_code}`)
- REST API routes (`/api/register`, `/api/login`, `/api/shorten`, `/api/my-urls`, `/api/stats/{short_code}`, `PUT /api/urls/{short_code}`, `DELETE /api/urls/{short_code}`)
- Ownership checks (`403 Forbidden` if another user tries to edit/delete your link)
- **7-day auto-expiration for guest links** (`cleanup_expired_urls()` sweeps expired guest links once on server startup, and `is_expired()` deletes expired links on access with `410 Gone`; logged-in users' links never expire)
- Server-side Pydantic URL validation on HTML forms too
- Redirect route `/{short_code}` at the very bottom

*(See the full `app/main.py` in this project for reference.)*

---

## Phase 6: Deploy Live with Neon PostgreSQL + Render

On Render's free tier, SQLite files (`shortener.db`) **get wiped** whenever the server restarts or redeploys. Using **Neon PostgreSQL** fixes that for free—while your laptop **keeps using SQLite automatically**!

### 6.1 Update `app/database.py` to support both SQLite (local) and Postgres (online)
Replace the `engine` lines in `app/database.py` with:
```python
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./shortener.db")

# SQLAlchemy 2.1 defaults to psycopg3; explicitly use psycopg2 (matches psycopg2-binary)
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg2://", 1)
elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg2://", 1)

# check_same_thread is only needed for SQLite, not PostgreSQL
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(DATABASE_URL, connect_args=connect_args)
```

### 6.2 Install the PostgreSQL driver (for Render)
```powershell
pip install psycopg2-binary
pip freeze > requirements.txt
```

### 6.3 Create a free Neon database
1. Sign up at [neon.tech](https://neon.tech) and create a free project.
2. Copy the **Connection String** (starts with `postgresql://...`).

### 6.4 Push your code to GitHub
Create an empty repository on GitHub, then run inside your project folder:
```powershell
git init
git add .
git commit -m "Initial URL Shortener with Auth, HTML/CSS UI, and Neon support"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/YOUR_REPO_NAME.git
git push -u origin main
```
*(Double-check `.env`, `.venv/`, and `shortener.db` are in `.gitignore` so they are not pushed.)*

### 6.5 Deploy on Render
1. Go to [render.com](https://render.com) → **New +** → **Web Service** → select your GitHub repo.
2. Settings:
   - **Runtime:** `Python 3`
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
3. Under **Environment Variables**, add:
   - `DATABASE_URL` → your **Neon connection string**
   - `SECRET_KEY` → any long random string
4. Click **Deploy Web Service**!

Once deployed, open your live Render URL to use the app, or visit `<your-url>/docs` to test the API!

---

## Troubleshooting: Adding a New Column Later (SQLite & Neon)

SQLAlchemy's `create_all()` creates **new** tables, but it does **not** add new columns to tables that already exist. If you add a column like `expires_at` to `models.py` after your database was already created, you'll see a `no such column` error.

- **Locally (SQLite):** stop `uvicorn` (`Ctrl + C`), delete `shortener.db`, and start `uvicorn` again:
  ```powershell
  Remove-Item shortener.db -ErrorAction SilentlyContinue
  ```
- **On Neon (PostgreSQL):** run this in Neon's **SQL Editor** (keeps all existing users & links):
  ```sql
  ALTER TABLE urls ADD COLUMN IF NOT EXISTS expires_at TIMESTAMP;
  CREATE INDEX IF NOT EXISTS ix_urls_expires_at ON urls (expires_at);
  ```
  Then click **Manual Deploy → Deploy latest commit** on Render.
