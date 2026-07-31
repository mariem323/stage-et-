"""
Connexion MySQL et gestion des comptes utilisateurs (inscription/connexion)
pour l'interface Flask de TestForge.

Configuration via variables d'environnement (valeurs par défaut adaptées à
une installation MySQL locale standard) :

    MYSQL_HOST      (défaut: localhost)
    MYSQL_PORT      (défaut: 3306)
    MYSQL_USER      (défaut: root)
    MYSQL_PASSWORD  (défaut: "")
    MYSQL_DATABASE  (défaut: testforge)

init_db() crée la base de données ET la table `users` si elles n'existent
pas encore -- aucune étape SQL manuelle n'est nécessaire au premier
lancement (à condition qu'un serveur MySQL tourne et que l'utilisateur
MYSQL_USER ait le droit de créer des bases de données).
"""

import os

import mysql.connector
from mysql.connector import errorcode
from werkzeug.security import check_password_hash, generate_password_hash


MYSQL_HOST = os.environ.get("MYSQL_HOST", "localhost")
MYSQL_PORT = int(os.environ.get("MYSQL_PORT", "3306"))
MYSQL_USER = os.environ.get("MYSQL_USER", "root")
MYSQL_PASSWORD = os.environ.get("MYSQL_PASSWORD", "")
MYSQL_DATABASE = os.environ.get("MYSQL_DATABASE", "testforge")


class UsernameTakenError(Exception):
    """Le nom d'utilisateur demandé existe déjà."""


class EmailTakenError(Exception):
    """L'adresse email demandée est déjà associée à un compte."""


def _connect(with_database=True):

    kwargs = {
        "host": MYSQL_HOST,
        "port": MYSQL_PORT,
        "user": MYSQL_USER,
        "password": MYSQL_PASSWORD,
    }

    if with_database:

        kwargs["database"] = MYSQL_DATABASE

    return mysql.connector.connect(**kwargs)


def init_db():
    """
    Crée la base de données `MYSQL_DATABASE` et la table `users` si elles
    n'existent pas déjà. À appeler une fois au démarrage de l'application.
    """

    conn = _connect(with_database=False)

    try:

        cursor = conn.cursor()

        cursor.execute(
            f"CREATE DATABASE IF NOT EXISTS `{MYSQL_DATABASE}` "
            f"CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
        )

        cursor.close()

    finally:

        conn.close()

    conn = _connect(with_database=True)

    try:

        cursor = conn.cursor()

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INT AUTO_INCREMENT PRIMARY KEY,
                username VARCHAR(80) NOT NULL UNIQUE,
                email VARCHAR(255) NOT NULL UNIQUE,
                password_hash VARCHAR(255) NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS analyses (
                id INT AUTO_INCREMENT PRIMARY KEY,
                user_id INT NOT NULL,
                job_id VARCHAR(32) NOT NULL,
                project_url VARCHAR(500) NOT NULL,
                model VARCHAR(150),
                method_count INT DEFAULT 0,
                generated_count INT DEFAULT 0,
                failed_count INT DEFAULT 0,
                compile_final_ok TINYINT(1) DEFAULT 0,
                duration FLOAT,
                status VARCHAR(20) NOT NULL,
                error_message TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                INDEX idx_user_created (user_id, created_at)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """)

        conn.commit()
        cursor.close()

    finally:

        conn.close()


def create_user(username, email, password):
    """
    Crée un nouvel utilisateur (mot de passe haché, jamais stocké en
    clair). Lève UsernameTakenError ou EmailTakenError si l'un des deux
    est déjà pris.
    """

    password_hash = generate_password_hash(password)

    conn = _connect()

    try:

        cursor = conn.cursor()

        try:

            cursor.execute(
                "INSERT INTO users (username, email, password_hash) VALUES (%s, %s, %s)",
                (username, email, password_hash),
            )

            conn.commit()

        except mysql.connector.Error as exc:

            if exc.errno == errorcode.ER_DUP_ENTRY:

                # Le message MySQL précise quelle contrainte UNIQUE a été violée.
                if "'username'" in str(exc) or ".username" in str(exc):

                    raise UsernameTakenError(username) from exc

                raise EmailTakenError(email) from exc

            raise

        finally:

            cursor.close()

    finally:

        conn.close()


def get_user_by_username(username):
    """Retourne le dict de l'utilisateur (ou None), par nom d'utilisateur."""

    conn = _connect()

    try:

        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM users WHERE username = %s", (username,))
        user = cursor.fetchone()
        cursor.close()

        return user

    finally:

        conn.close()


def verify_password(user, password):

    return check_password_hash(user["password_hash"], password)


def save_analysis(user_id, job_id, project_url, model, result=None, error=None, duration=None):
    """
    Enregistre en base le résumé d'une analyse terminée (succès ou échec),
    pour qu'il survive à un redémarrage du serveur (contrairement au
    dictionnaire JOBS, qui n'existe qu'en mémoire).
    """

    conn = _connect()

    try:

        cursor = conn.cursor()

        if result:

            cursor.execute(
                """
                INSERT INTO analyses
                    (user_id, job_id, project_url, model, method_count,
                     generated_count, failed_count, compile_final_ok,
                     duration, status, error_message)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    user_id, job_id, project_url, model,
                    result.get("method_count", 0),
                    result.get("generated_count", 0),
                    result.get("failed_count", 0),
                    1 if result.get("compile_final_ok") else 0,
                    duration, "success", None,
                ),
            )

        else:

            cursor.execute(
                """
                INSERT INTO analyses
                    (user_id, job_id, project_url, model, status, error_message, duration)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (user_id, job_id, project_url, model, "error", error, duration),
            )

        conn.commit()
        cursor.close()

    finally:

        conn.close()


def get_analyses_for_user(user_id, limit=100):
    """
    Retourne l'historique persistant des analyses d'un utilisateur, le plus
    récent en premier, sous une forme directement compatible avec le
    template history.html existant (job.url, job.model, job.result...).
    """

    conn = _connect()

    try:

        cursor = conn.cursor(dictionary=True)

        cursor.execute(
            "SELECT * FROM analyses WHERE user_id = %s ORDER BY created_at DESC LIMIT %s",
            (user_id, limit),
        )

        rows = cursor.fetchall()
        cursor.close()

    finally:

        conn.close()

    analyses = []

    for row in rows:

        analyses.append({
            "job_id": row["job_id"],
            "url": row["project_url"],
            "model": row["model"],
            "duration": row["duration"],
            "created_at": row["created_at"],
            "result": (
                {
                    "compile_final_ok": bool(row["compile_final_ok"]),
                    "generated_count": row["generated_count"],
                    "failed_count": row["failed_count"],
                    "method_count": row["method_count"],
                }
                if row["status"] == "success" else None
            ),
            "error": row["error_message"],
        })

    return analyses


def get_dashboard_stats(user_id):
    """Statistiques agrégées pour le tableau de bord d'un utilisateur."""

    conn = _connect()

    try:

        cursor = conn.cursor(dictionary=True)

        cursor.execute(
            """
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN compile_final_ok = 1 THEN 1 ELSE 0 END) AS successful
            FROM analyses WHERE user_id = %s
            """,
            (user_id,),
        )
        totals = cursor.fetchone()

        cursor.execute(
            "SELECT * FROM analyses WHERE user_id = %s ORDER BY created_at DESC LIMIT 1",
            (user_id,),
        )
        latest_row = cursor.fetchone()

        cursor.close()

    finally:

        conn.close()

    latest = None

    if latest_row:

        latest = {
            "url": latest_row["project_url"],
            "error": latest_row["error_message"],
            "result": (
                {"compile_final_ok": bool(latest_row["compile_final_ok"])}
                if latest_row["status"] == "success" else None
            ),
        }

    return {
        "total_jobs": totals["total"] or 0,
        "successful_jobs": totals["successful"] or 0,
        "latest": latest,
    }
