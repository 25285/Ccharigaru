from __future__ import annotations

import json
import io, secrets, threading, time, zipfile
from flask import session, g
import math
import os
import re
import sqlite3
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from urllib.error import URLError
from urllib.request import Request, urlopen
from docx import Document
from flask import Flask, jsonify, render_template, request
from pypdf import PdfReader
from werkzeug.utils import secure_filename

ROOT = Path(__file__).resolve().parent
DATA_DIR = Path(os.getenv("DOCKERBUDDY_DATA_DIR", ROOT / "data"))
UPLOAD_DIR = DATA_DIR / "uploads"
DB_PATH = DATA_DIR / "guests.sqlite3"
ALLOWED = {"pdf", "docx", "txt"}
STOPWORDS = set("a about after again against all am an and any are as at be because been before being below between both but by can could did do does doing down during each few for from further had has have having he her here hers herself him himself his how i if in into is it its itself just me more most my myself no nor not of off on once only or other our ours ourselves out over own same she should so some such than that the their theirs them themselves then there these they this those through to too under until up very was we were what when where which while who whom why will with would you your yours yourself yourselves docker".split())
app = Flask(__name__)
LIMIT = 5 * 1024 * 1024
TTL = 1800
app.config.update(SECRET_KEY=secrets.token_bytes(32), SESSION_COOKIE_HTTPONLY=True,
                  SESSION_COOKIE_SAMESITE="Strict", SESSION_COOKIE_SECURE=os.getenv("APP_ENV")=="production",
                  MAX_CONTENT_LENGTH=LIMIT+65536, MAX_FORM_PARTS=4)

def cleanup():
    with connect() as db:
        db.execute("DELETE FROM guests WHERE seen <= ?", (time.time()-TTL,))

def janitor():
    while True:
        time.sleep(60)
        try:
            cleanup()
        except sqlite3.Error:
            app.logger.exception("Guest cleanup failed")

@app.before_request
def guest():
    if request.path != "/" and not request.path.startswith("/api/"):
        return
    if request.method not in ("GET","HEAD") and request.headers.get("Sec-Fetch-Site","same-origin") != "same-origin":
        return jsonify(error="Open DockerBuddy directly."),403
    now=time.time()
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        sid=session.get("guest")
        row=db.execute("SELECT * FROM guests WHERE id=?", (sid,)).fetchone()
        if not row or row["seen"]<=now-TTL:
            if row:
                db.execute("DELETE FROM guests WHERE id=?", (sid,))
            sid=secrets.token_urlsafe(32)
            session["guest"]=sid
            db.execute("INSERT INTO guests VALUES(?,?,?,0)",(sid,now,now))
        elif now-row["window"]>=60:
            db.execute("UPDATE guests SET window=?,actions=0 WHERE id=?",(now,sid))
        elif row["actions"]>=30 and request.method=="POST":
            return jsonify(error="Please wait a minute before trying again."),429
        db.execute("UPDATE guests SET seen=?,actions=actions+? WHERE id=?",(now,int(request.method=="POST"),sid))
        g.owner=sid

@app.after_request
def privacy(response):
    response.headers["Cache-Control"]="private, no-store"
    response.headers["X-Frame-Options"]="DENY"
    return response

@app.delete("/api/session")
def clear():
    with connect() as db:
        db.execute("DELETE FROM guests WHERE id=?", (g.owner,))
    session.clear()
    return jsonify(ok=True)

def connect():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA secure_delete=ON")
    return db


def init_db():
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS guests (id TEXT PRIMARY KEY,seen REAL,window REAL,actions INTEGER);
        CREATE TABLE IF NOT EXISTS documents (
            id TEXT PRIMARY KEY, title TEXT NOT NULL, filename TEXT NOT NULL,
            owner TEXT NOT NULL REFERENCES guests(id) ON DELETE CASCADE, chunk_count INTEGER NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS chunks (
            id INTEGER PRIMARY KEY AUTOINCREMENT, document_id TEXT NOT NULL,
            title TEXT NOT NULL, content TEXT NOT NULL,
            FOREIGN KEY(document_id) REFERENCES documents(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS chunks_document ON chunks(document_id);
        """)


def extract(path, suffix):
    if suffix == "txt":
        return path.read().decode("utf-8",errors="replace")
    if suffix == "pdf":
        pdf=PdfReader(path)
        if len(pdf.pages)>100:
            raise ValueError("Choose a PDF with up to 100 pages.")
        return "\n".join(page.extract_text() or "" for page in pdf.pages)
    if suffix == "docx":
        with zipfile.ZipFile(path) as archive:
            if sum(f.file_size for f in archive.infolist())>20000000:
                raise ValueError("The expanded document is too large.")
        path.seek(0)
        doc = Document(path)
        parts = [p.text for p in doc.paragraphs]
        for table in doc.tables:
            parts.extend(" | ".join(cell.text for cell in row.cells) for row in table.rows)
        return "\n".join(parts)
    raise ValueError("That file type is not supported.")


def split_chunks(text: str, size: int = 1050, overlap: int = 180) -> list[str]:
    clean = re.sub(r"\s+", " ", text).strip()
    if not clean:
        return []
    out, start = [], 0
    while start < len(clean):
        end = min(start + size, len(clean))
        if end < len(clean):
            boundary = clean.rfind(". ", start + int(size * .65), end)
            if boundary > start:
                end = boundary + 1
        piece = clean[start:end].strip()
        if piece:
            out.append(piece)
        if end >= len(clean):
            break
        start = max(start + 1, end - overlap)
    return out


def terms(text: str) -> list[str]:
    words = [w for w in re.findall(r"[a-z0-9][a-z0-9_.:/-]*", text.lower()) if w not in STOPWORDS and len(w) > 1]
    return [w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w for w in words]


def retrieve(question: str, limit: int = 6):
    query = terms(question)
    if not query:
        return []
    qtf = Counter(query)
    with connect() as db:
        rows = db.execute("SELECT c.id,c.title,c.content,d.id AS document_id FROM chunks c JOIN documents d ON d.id=c.document_id WHERE d.owner=?", (g.owner,)).fetchall()
    if not rows:
        return []
    docs = [(row, Counter(terms(row["content"]))) for row in rows]
    df = Counter(t for _, tf in docs for t in set(tf))
    total = len(docs)
    scored = []
    for row, tf in docs:
        length_norm = 1 + .25 * sum(tf.values()) / 150
        score = sum(qtf[t] * (math.log(1 + (total - df[t] + .5) / (df[t] + .5))) * (tf[t] * 2.2 / (tf[t] + 1.2 * length_norm)) for t in qtf)
        if score:
            scored.append((score, row))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [{"title": r["title"], "content": r["content"], "document_id": r["document_id"], "score": s} for s, r in scored[:limit] if s > 0]


def is_docker_question(question: str) -> bool:
    q = question.lower()
    docker_terms = re.search(r"\bdocker\w*\b|\b(container|containers|dockerfile|compose|image|images|volume|volumes|registry|daemon|port mapping|map a port)\b", q)
    return bool(docker_terms)


def no_context_answer():
    return "I couldn't find that in my Docker notes. What would you like to know about Docker images or containers?"


def local_answer(question: str, passages: list[dict]) -> str:
    if not passages:
        return no_context_answer()
    qterms = set(terms(question))
    sentences = []
    for passage in passages:
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", passage["content"]):
            sentence = sentence.strip()
            overlap = len(qterms & set(terms(sentence)))
            if overlap and sentence not in [x[1] for x in sentences]:
                sentences.append((overlap / max(1, len(terms(sentence)) ** .35), sentence))
    sentences.sort(reverse=True)
    if not sentences:
        return no_context_answer()
    selected = [s for _, s in sentences[:2]]
    body = " ".join(selected)
    if len(body) > 540:
        body = body[:537].rsplit(" ", 1)[0] + "…"
    return body + "\n\nSource: " + ", ".join(dict.fromkeys(p["title"] for p in passages[:2]))


def llm_answer(question: str, passages: list[dict]):
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if not key:
        return None
    base = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    context = "\n\n".join(f"[Source: {p['title']}]\n{p['content']}" for p in passages)
    instructions = """You are DockerBuddy, a beginner-friendly Docker notes assistant. Answer strictly using only the supplied CONTEXT; do not use outside knowledge. The application has already determined the question is about Docker and that relevant note context exists. Explain simply and briefly (1–2 sentences, define unfamiliar terms at first use). If you include commands, put each command in a fenced code block and add one short line explaining what it does. Use a short numbered list only for steps. End with exactly one Source: line listing the note titles used. Never claim something the context does not support. If the context is insufficient, respond exactly: I couldn't find that in my Docker notes. What would you like to know about Docker images or containers?"""
    payload = json.dumps({"model": model, "temperature": 0.1, "messages": [{"role": "system", "content": instructions}, {"role": "user", "content": f"CONTEXT:\n{context}\n\nQUESTION:\n{question}"}]}).encode()
    api_request = Request(f"{base}/chat/completions", data=payload, headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    with urlopen(api_request, timeout=35) as response:
        answer = json.loads(response.read())["choices"][0]["message"]["content"].strip()
    # The server controls citations; discard any model-authored source line and append real retrieved titles.
    answer = re.sub(r"\n*Source:.*$", "", answer, flags=re.I | re.S).strip()
    titles = ", ".join(dict.fromkeys(p["title"] for p in passages[:2]))
    if not answer or "couldn't find that in my docker notes" in answer.lower():
        return no_context_answer()
    return answer + "\n\nSource: " + titles


@app.get("/")
def home():
    return render_template("index.html")


@app.get("/healthz")
def health_check():
    return jsonify(status="ok")


@app.get("/api/documents")
def list_documents():
    with connect() as db:
        rows = db.execute("SELECT id,title,filename,chunk_count,created_at FROM documents WHERE owner=? ORDER BY created_at DESC", (g.owner,)).fetchall()
    return jsonify({"documents": [dict(row) for row in rows], "llm_configured": bool(os.getenv("OPENAI_API_KEY", "").strip()), "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini")})


@app.post("/api/documents")
def upload_document():
    file = request.files.get("file")
    if not file or not file.filename:
        return jsonify(error="Choose a file to upload."), 400
    filename = secure_filename(file.filename)
    suffix = Path(filename).suffix.lower().lstrip(".")
    if suffix not in ALLOWED:
        return jsonify(error="Please upload a PDF, DOCX, or TXT file."), 400
    document_id = str(uuid.uuid4())
    data=file.read(LIMIT+1)
    if len(data)>LIMIT:
        return jsonify(error="Choose a file up to 5 MB."),413
    try:
        text = extract(io.BytesIO(data), suffix)
        if len(text)>250000:
            raise ValueError("Choose a document under 250,000 characters.")
        chunks = split_chunks(text)
        if not chunks:
            raise ValueError("No readable text was found. Scanned PDFs need OCR before they can be indexed.")
        title = Path(filename).stem[:100]
        created = datetime.now(timezone.utc).isoformat()
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT count(*) FROM documents WHERE owner=?", (g.owner,)).fetchone()[0]>=5:
                return jsonify(error="Remove a note first. Each session holds five files."),409
            db.execute("INSERT INTO documents VALUES(?,?,?,?,?,?)", (document_id, title, filename, g.owner, len(chunks), created))
            db.executemany("INSERT INTO chunks(document_id,title,content) VALUES(?,?,?)", [(document_id, title, chunk) for chunk in chunks])
        return jsonify(document={"id": document_id, "title": title, "filename": filename, "chunk_count": len(chunks), "created_at": created}), 201
    except Exception as exc:
        return jsonify(error=str(exc) if isinstance(exc, ValueError) else "I couldn't read that file. Please check it and try again."), 400


@app.delete("/api/documents/<document_id>")
def delete_document(document_id):
    with connect() as db:
        db.execute("PRAGMA foreign_keys = ON")
        row = db.execute("SELECT id FROM documents WHERE id=? AND owner=?", (document_id,g.owner)).fetchone()
        if not row:
            return jsonify(error="Document not found."), 404
        db.execute("DELETE FROM chunks WHERE document_id=?", (document_id,))
        db.execute("DELETE FROM documents WHERE id=?", (document_id,))
    return jsonify(ok=True)


@app.post("/api/chat")
def chat():
    data = request.get_json(silent=True) or {}
    if not isinstance(data,dict) or not isinstance(data.get("question"),str):
        return jsonify(error="Enter a question."),400
    question = (data.get("question") or "").strip()
    if not question:
        return jsonify(error="Type a question first."), 400
    if len(question) > 1600:
        return jsonify(error="Please keep your question under 1,600 characters."), 400
    if not is_docker_question(question):
        return jsonify(answer="I’m DockerBuddy, so I can only help with Docker questions.", sources=[], mode="guardrail")
    passages = retrieve(question)
    if not passages:
        return jsonify(answer=no_context_answer(), sources=[], mode="notes")
    try:
        answer = llm_answer(question, passages)
        if answer:
            mode = "llm"
        else:
            answer, mode = local_answer(question, passages), "local"
    except (URLError, TimeoutError, KeyError, ValueError, json.JSONDecodeError):
        answer, mode = local_answer(question, passages), "local"
    return jsonify(answer=answer, sources=list(dict.fromkeys(p["title"] for p in passages[:2])), mode=mode)


@app.errorhandler(413)
def too_large(_):
    return jsonify(error=f"That file is too large. The limit is {app.config['MAX_CONTENT_LENGTH'] // (1024 * 1024)} MB."), 413


init_db()
cleanup()
threading.Thread(target=janitor,daemon=True).start()
if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", "5000")), debug=False)

