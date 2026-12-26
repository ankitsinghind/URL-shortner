import secrets
import string
from datetime import datetime, timedelta, timezone

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.security import OAuth2PasswordRequestForm
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from sqlalchemy.orm import Session

from . import auth, models, schemas
from .database import SessionLocal, engine, get_db

models.Base.metadata.create_all(bind=engine)


# Runs once when the server starts to remove expired guest links
def cleanup_expired_urls():
    with SessionLocal() as db:
        now = datetime.now(timezone.utc)
        db.query(models.URL).filter(
            models.URL.expires_at.isnot(None),
            models.URL.expires_at < now,
        ).delete()
        db.commit()


cleanup_expired_urls()

app = FastAPI(title="URL Shortener")

# Serves CSS/images from the "static" folder at /static/...
app.mount("/static", StaticFiles(directory="static"), name="static")

# Tells FastAPI where to find our HTML template files
templates = Jinja2Templates(directory="templates")


# ---------------- Helper Functions ----------------


def generate_short_code(length: int = 6) -> str:
    chars = string.ascii_letters + string.digits  # a-z, A-Z, 0-9
    return "".join(secrets.choice(chars) for _ in range(length))


def create_unique_code(db: Session) -> str:
    short_code = generate_short_code()
    while db.query(models.URL).filter(models.URL.short_code == short_code).first():
        short_code = generate_short_code()
    return short_code


def is_expired(db_url: models.URL) -> bool:
    if db_url.expires_at is None:
        return False
    # SQLite returns naive datetimes (without tzinfo), so treat them as UTC
    expires_at = db_url.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) > expires_at


def get_links_for_home(db: Session, user):
    # Logged-in users see only THEIR links (so they can update/delete them safely)
    if user:
        return (
            db.query(models.URL)
            .filter(models.URL.owner_id == user.id)
            .order_by(models.URL.created_at.desc())
            .all()
        )
    return []


# ---------------- HTML Pages (No JS) ----------------


@app.get("/", response_class=HTMLResponse)
def home_page(request: Request, db: Session = Depends(get_db)):
    user = auth.get_current_user_optional(request, db)
    urls = get_links_for_home(db, user)
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"user": user, "urls": urls},
    )


@app.post("/shorten", response_class=HTMLResponse)
def shorten_from_form(
    request: Request,
    original_url: str = Form(...),
    db: Session = Depends(get_db),
):
    user = auth.get_current_user_optional(request, db)
    urls = get_links_for_home(db, user)

    # Validate URL using Pydantic schema (same rule as the REST API)
    try:
        validated = schemas.URLCreate(original_url=original_url)
    except ValidationError:
        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context={"user": user, "urls": urls, "error": "Please enter a valid URL (e.g. https://example.com)."},
            status_code=400,
        )

    short_code = create_unique_code(db)
    # Anonymous links expire after 7 days; logged-in users' links never expire
    expires_at = None if user else datetime.now(timezone.utc) + timedelta(days=7)
    db_url = models.URL(
        original_url=str(validated.original_url),
        short_code=short_code,
        owner_id=user.id if user else None,
        expires_at=expires_at,
    )
    db.add(db_url)
    db.commit()

    short_url = f"{request.base_url}{short_code}"
    urls = get_links_for_home(db, user)
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"user": user, "short_url": short_url, "urls": urls},
    )


# ---------------- HTML Auth Pages ----------------


@app.get("/register", response_class=HTMLResponse)
def register_page(request: Request):
    return templates.TemplateResponse(request=request, name="register.html", context={})


@app.post("/register", response_class=HTMLResponse)
def register_from_form(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    existing_user = db.query(models.User).filter(models.User.username == username).first()
    if existing_user:
        return templates.TemplateResponse(
            request=request,
            name="register.html",
            context={"error": "Username already taken."},
            status_code=400,
        )

    new_user = models.User(
        username=username,
        hashed_password=auth.hash_password(password),
    )
    db.add(new_user)
    db.commit()

    # Auto-login after registering by setting the JWT cookie
    token = auth.create_token({"sub": new_user.username})
    response = RedirectResponse(url="/", status_code=303)
    response.set_cookie(key="access_token", value=token, httponly=True, samesite="lax")
    return response


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse(request=request, name="login.html", context={})


@app.post("/login", response_class=HTMLResponse)
def login_from_form(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    user = db.query(models.User).filter(models.User.username == username).first()
    if not user or not auth.verify_password(password, user.hashed_password):
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={"error": "Invalid username or password."},
            status_code=401,
        )

    token = auth.create_token({"sub": user.username})
    response = RedirectResponse(url="/", status_code=303)
    response.set_cookie(key="access_token", value=token, httponly=True, samesite="lax")
    return response


@app.post("/logout")
def logout():
    response = RedirectResponse(url="/", status_code=303)
    response.delete_cookie(key="access_token")
    return response


# ---------------- Protected HTML Actions (Owner Only) ----------------


@app.post("/update/{short_code}")
def update_from_form(
    request: Request,
    short_code: str,
    original_url: str = Form(...),
    db: Session = Depends(get_db),
):
    user = auth.get_current_user_optional(request, db)
    if user is None:
        return RedirectResponse(url="/login", status_code=303)

    db_url = db.query(models.URL).filter(models.URL.short_code == short_code).first()
    if db_url is None:
        raise HTTPException(status_code=404, detail="Short URL not found")
    if db_url.owner_id != user.id:
        raise HTTPException(status_code=403, detail="You can only edit your own links")

    try:
        validated = schemas.URLUpdate(original_url=original_url)
    except ValidationError:
        raise HTTPException(status_code=400, detail="Invalid URL")

    db_url.original_url = str(validated.original_url)
    db.commit()
    return RedirectResponse(url="/", status_code=303)


@app.post("/delete/{short_code}")
def delete_from_form(
    request: Request,
    short_code: str,
    db: Session = Depends(get_db),
):
    user = auth.get_current_user_optional(request, db)
    if user is None:
        return RedirectResponse(url="/login", status_code=303)

    db_url = db.query(models.URL).filter(models.URL.short_code == short_code).first()
    if db_url is None:
        raise HTTPException(status_code=404, detail="Short URL not found")
    if db_url.owner_id != user.id:
        raise HTTPException(status_code=403, detail="You can only delete your own links")

    db.delete(db_url)
    db.commit()
    return RedirectResponse(url="/", status_code=303)


# ---------------- Health Check ----------------


@app.get("/health")
async def health_check():
    return {"status": "ok"}


# ---------------- REST API Routes (for /docs) ----------------


@app.post("/api/register", response_model=schemas.UserInfo, status_code=201)
def api_register(payload: schemas.UserCreate, db: Session = Depends(get_db)):
    existing_user = db.query(models.User).filter(models.User.username == payload.username).first()
    if existing_user:
        raise HTTPException(status_code=400, detail="Username already taken")

    new_user = models.User(
        username=payload.username,
        hashed_password=auth.hash_password(payload.password),
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return new_user


@app.post("/api/login")
def api_login(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    user = db.query(models.User).filter(models.User.username == form_data.username).first()
    if not user or not auth.verify_password(form_data.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid username or password")

    access_token = auth.create_token({"sub": user.username})
    return {"access_token": access_token, "token_type": "bearer"}


@app.post("/api/shorten", response_model=schemas.URLInfo, status_code=201)
def create_short_url(
    payload: schemas.URLCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user_api),
):
    short_code = create_unique_code(db)
    db_url = models.URL(
        original_url=str(payload.original_url),
        short_code=short_code,
        owner_id=current_user.id,
    )
    db.add(db_url)
    db.commit()
    db.refresh(db_url)
    return db_url


@app.get("/api/my-urls", response_model=list[schemas.URLInfo])
def get_my_urls(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user_api),
):
    return (
        db.query(models.URL)
        .filter(models.URL.owner_id == current_user.id)
        .order_by(models.URL.created_at.desc())
        .all()
    )


@app.get("/api/stats/{short_code}", response_model=schemas.URLInfo)
def get_url_stats(short_code: str, db: Session = Depends(get_db)):
    db_url = db.query(models.URL).filter(models.URL.short_code == short_code).first()
    if db_url is None:
        raise HTTPException(status_code=404, detail="Short URL not found")
    if is_expired(db_url):
        db.delete(db_url)
        db.commit()
        raise HTTPException(status_code=410, detail="Short URL has expired")
    return db_url


@app.put("/api/urls/{short_code}", response_model=schemas.URLInfo)
def update_short_url(
    short_code: str,
    payload: schemas.URLUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user_api),
):
    db_url = db.query(models.URL).filter(models.URL.short_code == short_code).first()
    if db_url is None:
        raise HTTPException(status_code=404, detail="Short URL not found")
    if db_url.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="You can only edit your own links")

    db_url.original_url = str(payload.original_url)
    db.commit()
    db.refresh(db_url)
    return db_url


@app.delete("/api/urls/{short_code}")
def delete_short_url(
    short_code: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user_api),
):
    db_url = db.query(models.URL).filter(models.URL.short_code == short_code).first()
    if db_url is None:
        raise HTTPException(status_code=404, detail="Short URL not found")
    if db_url.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="You can only delete your own links")

    db.delete(db_url)
    db.commit()
    return {"message": f"Deleted {short_code}"}


# ---------------- Redirect Route (Always Keep Last!) ----------------


@app.get("/{short_code}")
def redirect_to_url(short_code: str, db: Session = Depends(get_db)):
    db_url = db.query(models.URL).filter(models.URL.short_code == short_code).first()
    if db_url is None:
        raise HTTPException(status_code=404, detail="Short URL not found")
    if is_expired(db_url):
        db.delete(db_url)
        db.commit()
        raise HTTPException(status_code=410, detail="Short URL has expired")

    db_url.clicks += 1
    db.commit()
    return RedirectResponse(url=db_url.original_url, status_code=307)
