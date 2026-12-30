from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, create_engine, select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./bookstack.db")
TOKEN_SECRET = os.getenv("TOKEN_SECRET", "dev-only-change-this-secret")
LOAN_DAYS = int(os.getenv("LOAN_DAYS", "14"))
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg://", 1)
elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {})
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

class Base(DeclarativeBase): pass

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(256))
    role: Mapped[str] = mapped_column(String(16), default="student")
    active: Mapped[bool] = mapped_column(Boolean, default=True)

class Book(Base):
    __tablename__ = "books"
    id: Mapped[int] = mapped_column(primary_key=True)
    isbn: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(240), index=True)
    author: Mapped[str] = mapped_column(String(160), index=True)
    department: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    published_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    copies: Mapped[list[Copy]] = relationship(back_populates="book", cascade="all, delete-orphan")

class Copy(Base):
    __tablename__ = "copies"
    id: Mapped[int] = mapped_column(primary_key=True)
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), index=True)
    barcode: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    book: Mapped[Book] = relationship(back_populates="copies")

class Loan(Base):
    __tablename__ = "loans"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    copy_id: Mapped[int] = mapped_column(ForeignKey("copies.id"), index=True)
    borrowed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    returned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    borrower: Mapped[User] = relationship()
    copy: Mapped[Copy] = relationship()

Base.metadata.create_all(engine)

def db_session():
    with SessionLocal() as session:
        yield session

DB = Annotated[Session, Depends(db_session)]

def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return salt.hex() + "$" + digest.hex()

def verify_password(password: str, stored: str) -> bool:
    try:
        salt_hex, digest_hex = stored.split("$")
        digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), n=2**14, r=8, p=1)
        return hmac.compare_digest(digest.hex(), digest_hex)
    except (ValueError, TypeError): return False

def issue_token(user: User) -> str:
    payload = f"{user.id}:{int(time.time()) + 86400}"
    sig = hmac.new(TOKEN_SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return payload + "." + sig

def current_user(db: DB, authorization: Annotated[str | None, Header()] = None) -> User:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Bearer token required")
    token = authorization[7:]
    try:
        payload, sig = token.rsplit(".", 1)
        expected = hmac.new(TOKEN_SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected): raise ValueError()
        user_id, expires = payload.split(":")
        if int(expires) < time.time(): raise ValueError()
    except ValueError:
        raise HTTPException(401, "Invalid or expired token")
    user = db.get(User, int(user_id))
    if user is None or not user.active: raise HTTPException(401, "Account unavailable")
    return user

Current = Annotated[User, Depends(current_user)]
def require_staff(user: Current) -> User:
    if user.role != "staff": raise HTTPException(403, "Staff access required")
    return user
Staff = Annotated[User, Depends(require_staff)]

class RegisterIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=200)
class LoginIn(BaseModel): email: str; password: str
class TokenOut(BaseModel): access_token: str; token_type: str = "bearer"
class BookIn(BaseModel):
    isbn: str = Field(min_length=1, max_length=20)
    title: str = Field(min_length=1, max_length=240)
    author: str = Field(min_length=1, max_length=160)
    department: str | None = Field(default=None, max_length=100)
    published_year: int | None = Field(default=None, ge=1000, le=2100)
    copies: int = Field(default=1, ge=0, le=500)
class BookUpdateIn(BaseModel):
    isbn: str | None = Field(default=None, min_length=1, max_length=20)
    title: str | None = Field(default=None, min_length=1, max_length=240)
    author: str | None = Field(default=None, min_length=1, max_length=160)
    department: str | None = Field(default=None, max_length=100)
    published_year: int | None = Field(default=None, ge=1000, le=2100)
class BookOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int; isbn: str; title: str; author: str; department: str | None; published_year: int | None
    total_copies: int; available_copies: int
class LoanOut(BaseModel):
    id: int; book_id: int; title: str; barcode: str; borrowed_at: datetime; due_at: datetime; returned_at: datetime | None

app = FastAPI(title="BookStack API", version="1.0.0", description="Library catalogue and circulation API for VIT Vellore.")

def book_view(db: Session, book: Book) -> dict:
    total = db.scalar(select(func.count(Copy.id)).where(Copy.book_id == book.id)) or 0
    out = db.scalar(select(func.count(Copy.id)).where(Copy.book_id == book.id, ~select(Loan.id).where(Loan.copy_id == Copy.id, Loan.returned_at.is_(None)).exists())) or 0
    return {"id": book.id, "isbn": book.isbn, "title": book.title, "author": book.author, "department": book.department, "published_year": book.published_year, "total_copies": total, "available_copies": out}

def loan_view(loan: Loan) -> dict:
    return {"id": loan.id, "book_id": loan.copy.book_id, "title": loan.copy.book.title, "barcode": loan.copy.barcode, "borrowed_at": loan.borrowed_at, "due_at": loan.due_at, "returned_at": loan.returned_at}

@app.get("/health")
def health(): return {"status": "ok"}

@app.post("/auth/register", response_model=TokenOut, status_code=201, tags=["Authentication"])
def register(body: RegisterIn, db: DB):
    user = User(email=body.email.strip().lower(), name=body.name.strip(), password_hash=hash_password(body.password), role="student")
    db.add(user)
    try: db.commit()
    except IntegrityError: db.rollback(); raise HTTPException(409, "Email already registered")
    db.refresh(user)
    return {"access_token": issue_token(user)}

@app.post("/auth/login", response_model=TokenOut, tags=["Authentication"])
def login(body: LoginIn, db: DB):
    user = db.scalar(select(User).where(User.email == body.email.strip().lower()))
    if not user or not verify_password(body.password, user.password_hash) or not user.active: raise HTTPException(401, "Invalid email or password")
    return {"access_token": issue_token(user)}

@app.get("/books", response_model=list[BookOut], tags=["Catalogue"])
def list_books(db: DB, q: str | None = None, department: str | None = None, available: bool | None = None, limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)):
    stmt = select(Book).order_by(Book.title).limit(limit).offset(offset)
    if q: stmt = stmt.where((Book.title.ilike(f"%{q}%")) | (Book.author.ilike(f"%{q}%")) | (Book.isbn.ilike(f"%{q}%")))
    if department: stmt = stmt.where(Book.department.ilike(department))
    rows = [book_view(db, b) for b in db.scalars(stmt)]
    return [b for b in rows if b["available_copies"] > 0] if available else rows

@app.get("/books/{book_id}", response_model=BookOut, tags=["Catalogue"])
def get_book(book_id: int, db: DB):
    book = db.get(Book, book_id)
    if not book: raise HTTPException(404, "Book not found")
    return book_view(db, book)

@app.post("/staff/books", response_model=BookOut, status_code=201, tags=["Staff"])
def create_book(body: BookIn, db: DB, _: Staff):
    book = Book(isbn=body.isbn.strip(), title=body.title.strip(), author=body.author.strip(), department=body.department, published_year=body.published_year)
    db.add(book)
    try:
        db.flush()
        for n in range(body.copies): db.add(Copy(book_id=book.id, barcode=f"{book.isbn}-{n+1:03d}"))
        db.commit()
    except IntegrityError: db.rollback(); raise HTTPException(409, "ISBN or generated barcode already exists")
    db.refresh(book)
    return book_view(db, book)

@app.post("/staff/books/{book_id}/copies", response_model=BookOut, tags=["Staff"])
def add_copies(book_id: int, db: DB, _: Staff, count: int = Query(ge=1, le=500)):
    book = db.get(Book, book_id)
    if not book: raise HTTPException(404, "Book not found")
    existing = db.scalar(select(func.count(Copy.id)).where(Copy.book_id == book_id)) or 0
    for n in range(count): db.add(Copy(book_id=book_id, barcode=f"{book.isbn}-{existing+n+1:03d}"))
    db.commit()
    return book_view(db, book)

@app.patch("/staff/books/{book_id}", response_model=BookOut, tags=["Staff"])
def update_book(book_id: int, body: BookUpdateIn, db: DB, _: Staff):
    book = db.get(Book, book_id)
    if not book: raise HTTPException(404, "Book not found")
    changes = body.model_dump(exclude_unset=True)
    if not changes: raise HTTPException(422, "Provide at least one field to update")
    for key, value in changes.items():
        setattr(book, key, value.strip() if isinstance(value, str) and key != "department" else value)
    try: db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "ISBN already exists")
    db.refresh(book)
    return book_view(db, book)

@app.delete("/staff/books/{book_id}", status_code=204, tags=["Staff"])
def delete_book(book_id: int, db: DB, _: Staff):
    book = db.get(Book, book_id)
    if not book: raise HTTPException(404, "Book not found")
    if db.scalar(select(Loan.id).join(Copy).where(Copy.book_id == book_id)): raise HTTPException(409, "Book has borrowing history and cannot be deleted")
    db.delete(book); db.commit()

@app.post("/books/{book_id}/borrow", response_model=LoanOut, status_code=201, tags=["Circulation"])
def borrow(book_id: int, db: DB, user: Current):
    if user.role != "student": raise HTTPException(403, "Only students can borrow books")
    book = db.get(Book, book_id)
    if not book: raise HTTPException(404, "Book not found")
    active_count = db.scalar(select(func.count(Loan.id)).where(Loan.user_id == user.id, Loan.returned_at.is_(None))) or 0
    if active_count >= 5: raise HTTPException(409, "Maximum of 5 active loans reached")
    copy = db.scalar(select(Copy).where(Copy.book_id == book_id, ~select(Loan.id).where(Loan.copy_id == Copy.id, Loan.returned_at.is_(None)).exists()).limit(1))
    if not copy: raise HTTPException(409, "No copies are currently available")
    loan = Loan(user_id=user.id, copy_id=copy.id, due_at=datetime.now(timezone.utc) + timedelta(days=LOAN_DAYS))
    db.add(loan); db.commit(); db.refresh(loan)
    return loan_view(loan)

@app.post("/loans/{loan_id}/return", response_model=LoanOut, tags=["Circulation"])
def return_loan(loan_id: int, db: DB, user: Current):
    loan = db.get(Loan, loan_id)
    if not loan: raise HTTPException(404, "Loan not found")
    if user.role != "staff" and loan.user_id != user.id: raise HTTPException(403, "Cannot return another user's loan")
    if loan.returned_at is not None: raise HTTPException(409, "Loan has already been returned")
    loan.returned_at = datetime.now(timezone.utc); db.commit(); db.refresh(loan)
    return loan_view(loan)

@app.get("/me/loans", response_model=list[LoanOut], tags=["Circulation"])
def my_loans(db: DB, user: Current, history: bool = False):
    stmt = select(Loan).where(Loan.user_id == user.id)
    if not history: stmt = stmt.where(Loan.returned_at.is_(None))
    return [loan_view(x) for x in db.scalars(stmt.order_by(Loan.borrowed_at.desc()))]

@app.get("/staff/loans", response_model=list[LoanOut], tags=["Staff"])
def all_loans(db: DB, _: Staff, active: bool | None = None, limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)):
    stmt = select(Loan).order_by(Loan.borrowed_at.desc()).limit(limit).offset(offset)
    if active is True: stmt = stmt.where(Loan.returned_at.is_(None))
    if active is False: stmt = stmt.where(Loan.returned_at.is_not(None))
    return [loan_view(x) for x in db.scalars(stmt)]
