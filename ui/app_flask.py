"""
Interface web (Flask) du générateur automatique de tests unitaires.

Objectif : ne plus jamais modifier de chemin dans le code. L'utilisateur
colle l'URL du dépôt GitHub à tester, clique sur un bouton, et toute la
chaîne (clonage -> analyse -> génération des tests par IA -> compilation ->
correction automatique -> rapport) s'exécute automatiquement, avec les logs
affichés en direct dans le navigateur (via Server-Sent Events).

Lancement (depuis le dossier AutoUnitTestGenerator) :
    python ui/app_flask.py
puis ouvrir http://127.0.0.1:5000 dans le navigateur.
"""

import io
import os
import re
import secrets
import shutil
import sys
import threading
import time
import uuid
import zipfile
from functools import wraps
from queue import Queue, Empty

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from flask import (
    Flask, render_template, request, redirect, url_for,
    Response, send_file, abort, jsonify, session,
)

import db
import generator
from ai.ollama_client import MODEL, list_available_models


app = Flask(__name__)

# ---------------------------------------------------------------------------
# Session : clé secrète persistée dans un fichier local (créée au premier
# lancement) pour que les sessions ne soient pas invalidées à chaque
# redémarrage du serveur.
# ---------------------------------------------------------------------------
SECRET_KEY_PATH = os.path.join(os.path.dirname(__file__), ".flask_secret_key")


def _load_or_create_secret_key():

    if os.path.exists(SECRET_KEY_PATH):

        with open(SECRET_KEY_PATH, "r", encoding="utf-8") as f:

            key = f.read().strip()

            if key:

                return key

    key = secrets.token_hex(32)

    with open(SECRET_KEY_PATH, "w", encoding="utf-8") as f:

        f.write(key)

    return key


app.secret_key = _load_or_create_secret_key()


def login_required(view_func):
    """Redirige vers /login si l'utilisateur n'est pas connecté."""

    @wraps(view_func)
    def wrapped_view(*args, **kwargs):

        if "user_id" not in session:

            return redirect(url_for("login", next=request.path))

        return view_func(*args, **kwargs)

    return wrapped_view


@app.context_processor
def inject_current_user():
    """Rend session['username'] disponible dans TOUS les templates."""

    return {"current_username": session.get("username")}

# ---------------------------------------------------------------------------
# Stockage en mémoire des jobs (un job = une génération lancée)
# ---------------------------------------------------------------------------
# NB : stockage simple en mémoire, suffisant pour un usage local mono-utilisateur.
JOBS = {}
JOBS_LOCK = threading.Lock()

GITHUB_URL_RE = re.compile(r"^https?://(www\.)?github\.com/[\w.-]+/[\w.-]+(\.git)?/?$")

# Règles de validation de saisie pour l'inscription. Appliquées côté
# serveur (source de vérité, ne peut pas être contournée) ET reproduites
# en JavaScript côté client pour un retour immédiat pendant la frappe.
USERNAME_RE = re.compile(r"^[A-Za-z0-9_-]{3,30}$")
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
PASSWORD_RE = re.compile(r"^(?=.*[A-Za-z])(?=.*\d).{8,}$")

EXAMPLE_PROJECTS = [
    {"label": "Calculator (Maven, simple)", "url": "https://github.com/mchatrola/calculator.git"},
    {"label": "Hello World (Maven + JUnit)", "url": "https://github.com/LableOrg/java-maven-junit-helloworld.git"},
]


def is_probably_github_url(url):
    return bool(GITHUB_URL_RE.match(url.strip()))


class QueueLogWriter(io.StringIO):
    """Ecrit dans la file d'attente d'un job (pour le SSE) et dans son log_text."""

    def __init__(self, job):
        super().__init__()
        self.job = job

    def write(self, chunk):
        if chunk:
            with JOBS_LOCK:
                self.job["log_text"] += chunk
            self.job["queue"].put(chunk)
        return len(chunk)

    def flush(self):
        pass


class ThreadLocalStdout:
    """
    Remplace sys.stdout UNE SEULE FOIS, globalement, au démarrage de l'app.

    Chaque thread de job a son propre "writer" enregistré dans un stockage
    thread-local ; les autres threads (le serveur Flask, la console, etc.)
    continuent d'écrire normalement sur la vraie sortie standard. Cela évite
    de casser les logs de tout le process quand un job tourne en arrière-plan
    (contrairement à un simple `sys.stdout = ...` global), et permet à
    plusieurs jobs de tourner en parallèle sans se marcher dessus.
    """

    def __init__(self, real_stdout):
        self._real_stdout = real_stdout
        self._local = threading.local()

    def set_writer(self, writer):
        self._local.writer = writer

    def clear_writer(self):
        self._local.writer = None

    def _current(self):
        return getattr(self._local, "writer", None) or self._real_stdout

    def write(self, chunk):
        return self._current().write(chunk)

    def flush(self):
        self._current().flush()


_REAL_STDOUT = sys.stdout
THREAD_STDOUT = ThreadLocalStdout(_REAL_STDOUT)
sys.stdout = THREAD_STDOUT


def run_job(job_id, url, model, generate_explanations, user_id):
    job = JOBS[job_id]
    THREAD_STDOUT.set_writer(QueueLogWriter(job))

    try:
        result = generator.run(
            project_url=url,
            model=model,
            generate_explanations=generate_explanations,
        )
        job["result"] = result
    except Exception as exc:
        job["error"] = str(exc)
    finally:
        THREAD_STDOUT.clear_writer()
        job["done"] = True
        job["duration"] = round(time.time() - job["start_time"], 1)

        # Persiste le résumé en base (survit à un redémarrage du serveur,
        # contrairement au dictionnaire JOBS). Un échec d'écriture ici ne
        # doit pas faire planter le job : l'utilisateur a déjà son résultat
        # à l'écran dans tous les cas.
        try:
            db.save_analysis(
                user_id=user_id, job_id=job_id, project_url=url,
                model=job["model"], result=job.get("result"),
                error=job.get("error"), duration=job["duration"],
            )
        except Exception as db_exc:
            print(f"[WARNING] Échec de l'enregistrement de l'historique en base : {db_exc}")

        job["queue"].put(None)  # sentinel : fin du flux


def get_prereqs():
    available_models = list_available_models()
    return {
        "ollama_ok": len(available_models) > 0,
        "git_ok": shutil.which("git") is not None,
        "mvn_ok": shutil.which("mvn") is not None or shutil.which("mvn.cmd") is not None,
        "available_models": available_models,
    }


def render_analysis_page(error=None, previous_url="", status=200):
    """Rend la page de lancement d'une analyse avec les options actuelles."""
    prereqs = get_prereqs()
    model_options = [MODEL] + [m for m in prereqs["available_models"] if m != MODEL]
    return render_template(
        "index.html",
        active_page="analysis",
        default_model=MODEL,
        model_options=model_options,
        prereqs=prereqs,
        examples=EXAMPLE_PROJECTS,
        error=error,
        previous_url=previous_url,
    ), status


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Authentification
# ---------------------------------------------------------------------------

@app.route("/register", methods=["GET", "POST"])
def register():

    if session.get("user_id"):

        return redirect(url_for("index"))

    if request.method == "GET":

        return render_template("register.html")

    username = request.form.get("username", "").strip()
    email = request.form.get("email", "").strip()
    password = request.form.get("password", "")
    password_confirm = request.form.get("password_confirm", "")

    error = None

    if not username or not email or not password or not password_confirm:

        error = "Tous les champs sont obligatoires."

    elif not USERNAME_RE.match(username):

        error = (
            "Le nom d'utilisateur doit contenir entre 3 et 30 caractères : "
            "lettres, chiffres, tiret ou underscore uniquement (pas d'espace ni d'accent)."
        )

    elif not EMAIL_RE.match(email):

        error = "Adresse email invalide (format attendu : nom@domaine.ext)."

    elif not PASSWORD_RE.match(password):

        error = (
            "Le mot de passe doit contenir au moins 8 caractères, "
            "avec au moins une lettre et un chiffre."
        )

    elif password != password_confirm:

        error = "Les mots de passe ne correspondent pas."

    if error:

        return render_template(
            "register.html", error=error,
            previous_username=username, previous_email=email,
        ), 400

    try:

        db.create_user(username, email, password)

    except db.UsernameTakenError:

        return render_template(
            "register.html", error="Ce nom d'utilisateur est déjà pris.",
            previous_email=email,
        ), 400

    except db.EmailTakenError:

        return render_template(
            "register.html", error="Cette adresse email est déjà utilisée.",
            previous_username=username,
        ), 400

    except Exception as exc:

        return render_template(
            "register.html",
            error=f"Impossible de créer le compte (base de données) : {exc}",
            previous_username=username, previous_email=email,
        ), 500

    return redirect(url_for("login", registered="1"))


@app.route("/login", methods=["GET", "POST"])
def login():

    if session.get("user_id"):

        return redirect(url_for("index"))

    if request.method == "GET":

        return render_template("login.html", just_registered=request.args.get("registered") == "1")

    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")

    error = None
    user = None

    if not username or not password:

        error = "Merci de renseigner ton nom d'utilisateur et ton mot de passe."

    if not error:

        try:

            user = db.get_user_by_username(username)

        except Exception as exc:

            error = f"Base de données inaccessible : {exc}"

    if not error and (not user or not db.verify_password(user, password)):

        error = "Nom d'utilisateur ou mot de passe incorrect."

    if error:

        return render_template("login.html", error=error, previous_username=username), 400

    session["user_id"] = user["id"]
    session["username"] = user["username"]

    next_url = request.args.get("next")

    return redirect(next_url or url_for("index"))


@app.route("/logout")
def logout():

    session.clear()

    return redirect(url_for("login"))


@app.errorhandler(404)
def handle_not_found(_error):
    prereqs = get_prereqs()
    model_options = [MODEL] + [m for m in prereqs["available_models"] if m != MODEL]
    return render_template(
        "index.html",
        active_page="analysis",
        default_model=MODEL,
        model_options=model_options,
        prereqs=prereqs,
        examples=EXAMPLE_PROJECTS,
        error=(
            "Cette page n'existe pas ou plus (le job a peut-être expiré, ou le "
            "serveur a été redémarré depuis). Relance une nouvelle analyse ci-dessous."
        ),
    ), 404


@app.route("/", methods=["GET"])
@login_required
def index():
    with JOBS_LOCK:
        running_jobs = [
            job for job in JOBS.values()
            if job.get("user_id") == session["user_id"] and not job["done"]
        ]

    try:
        stats = db.get_dashboard_stats(session["user_id"])
    except Exception as exc:
        stats = {"total_jobs": 0, "successful_jobs": 0, "latest": None}
        print(f"[WARNING] Statistiques du tableau de bord indisponibles : {exc}")

    return render_template(
        "dashboard.html",
        active_page="dashboard",
        total_jobs=stats["total_jobs"] + len(running_jobs),
        completed_jobs=stats["total_jobs"],
        successful_jobs=stats["successful_jobs"],
        latest=stats["latest"],
    )


@app.route("/analysis", methods=["GET"])
@login_required
def analysis():
    return render_analysis_page()


@app.route("/history", methods=["GET"])
@login_required
def history():
    try:
        analyses = db.get_analyses_for_user(session["user_id"])
    except Exception as exc:
        return render_template(
            "history.html", active_page="history", jobs=[],
            db_error=f"Historique indisponible (base de données) : {exc}",
        )
    return render_template("history.html", active_page="history", jobs=analyses)


@app.route("/run", methods=["POST"])
@login_required
def run():
    url = request.form.get("project_url", "").strip()
    model = request.form.get("model", "").strip() or None
    generate_explanations = request.form.get("generate_explanations") == "on"

    if not url or not is_probably_github_url(url):
        prereqs = get_prereqs()
        model_options = [MODEL] + [m for m in prereqs["available_models"] if m != MODEL]
        return render_template(
            "index.html",
            active_page="analysis",
            default_model=MODEL,
            model_options=model_options,
            prereqs=prereqs,
            examples=EXAMPLE_PROJECTS,
            error="URL GitHub invalide. Format attendu : https://github.com/utilisateur/projet.git",
            previous_url=url,
        ), 400

    job_id = uuid.uuid4().hex[:12]
    JOBS[job_id] = {
        "queue": Queue(),
        "log_text": "",
        "result": None,
        "error": None,
        "done": False,
        "start_time": time.time(),
        "duration": None,
        "url": url,
        "model": model or MODEL,
        "generate_explanations": generate_explanations,
        "user_id": session["user_id"],
    }

    thread = threading.Thread(
        target=run_job, args=(job_id, url, model, generate_explanations, session["user_id"]), daemon=True
    )
    thread.start()

    return redirect(url_for("progress", job_id=job_id))


@app.route("/progress/<job_id>")
@login_required
def progress(job_id):
    job = JOBS.get(job_id)
    if not job:
        abort(404)
    if job["done"]:
        return redirect(url_for("results", job_id=job_id))
    return render_template("progress.html", active_page="analysis", job_id=job_id, url=job["url"], model=job["model"])


@app.route("/stream/<job_id>")
@login_required
def stream(job_id):
    job = JOBS.get(job_id)
    if not job:
        abort(404)

    def event_stream():
        q = job["queue"]
        while True:
            try:
                chunk = q.get(timeout=30)
            except Empty:
                yield ": keep-alive\n\n"
                continue

            if chunk is None:
                if job["error"]:
                    yield f"event: failed\ndata: {job['error']}\n\n"
                else:
                    yield "event: done\ndata: ok\n\n"
                break

            for line in chunk.splitlines():
                if line.strip():
                    yield f"data: {line}\n\n"

    return Response(event_stream(), mimetype="text/event-stream")


@app.route("/results/<job_id>")
@login_required
def results(job_id):
    job = JOBS.get(job_id)
    if not job:
        abort(404)
    if not job["done"]:
        return redirect(url_for("progress", job_id=job_id))
    if job["error"]:
        return render_template("progress.html", active_page="analysis", job_id=job_id, url=job["url"], model=job["model"],
                                fatal_error=job["error"], log_text=job["log_text"])

    result = job["result"]
    report_content = None
    if result and os.path.exists(result["report_path"]):
        with open(result["report_path"], "r", encoding="utf-8") as f:
            report_content = f.read()

    success_ratio = 0
    if result and result["method_count"]:
        success_ratio = round(
            (result["method_count"] - result["failed_count"]) / result["method_count"] * 100
        )

    return render_template(
        "results.html",
        active_page="analysis",
        job_id=job_id,
        result=result,
        report_content=report_content,
        success_ratio=success_ratio,
        generate_explanations=job["generate_explanations"],
        duration=job["duration"],
    )


@app.route("/download/report/<job_id>")
@login_required
def download_report(job_id):
    job = JOBS.get(job_id)
    if not job or not job.get("result"):
        abort(404)
    report_path = job["result"]["report_path"]
    if not os.path.exists(report_path):
        abort(404)
    return send_file(report_path, as_attachment=True, download_name="report.txt")


@app.route("/download/test/<job_id>/<test_class_name>")
@login_required
def download_test(job_id, test_class_name):
    job = JOBS.get(job_id)
    if not job or not job.get("result"):
        abort(404)
    for test in job["result"]["tests"]:
        if test["test_class_name"] == test_class_name:
            buffer = io.BytesIO(test["code"].encode("utf-8"))
            return send_file(
                buffer, as_attachment=True,
                download_name=f"{test_class_name}.java", mimetype="text/x-java-source",
            )
    abort(404)


@app.route("/download/tests-zip/<job_id>")
@login_required
def download_tests_zip(job_id):
    job = JOBS.get(job_id)
    if not job or not job.get("result"):
        abort(404)

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for test in job["result"]["tests"]:
            package_path = test["package_name"].replace(".", "/") if test["package_name"] else ""
            arcname = (
                os.path.join(package_path, f"{test['test_class_name']}.java")
                if package_path else f"{test['test_class_name']}.java"
            )
            zf.writestr(arcname, test["code"])
    buffer.seek(0)

    return send_file(
        buffer, as_attachment=True,
        download_name="tests_generes.zip", mimetype="application/zip",
    )


@app.route("/api/prereqs")
@login_required
def api_prereqs():
    return jsonify(get_prereqs())


if __name__ == "__main__":
    # Crée la base de données et la table `users` si elles n'existent pas.
    # En cas d'échec (MySQL non démarré, identifiants invalides...), on
    # affiche un message clair mais on laisse quand même le serveur
    # démarrer : les pages non protégées restent consultables, et l'erreur
    # réelle s'affichera proprement sur /register ou /login si on l'atteint.
    try:

        db.init_db()
        print(f"[OK] Base de données '{db.MYSQL_DATABASE}' prête (MySQL sur {db.MYSQL_HOST}:{db.MYSQL_PORT}).")

    except Exception as exc:

        print(f"[ERREUR] Impossible d'initialiser MySQL : {exc}")
        print(
            "[ERREUR] Vérifie que MySQL est démarré et que MYSQL_HOST/MYSQL_USER/"
            "MYSQL_PASSWORD sont corrects (variables d'environnement)."
        )

    # threaded=True est indispensable : une requête (le stream SSE) doit pouvoir
    # être servie pendant que le job tourne dans son propre thread.
    app.run(host="127.0.0.1", port=5000, debug=True, threaded=True)