-- Script de référence pour créer manuellement la base de données TestForge.
--
-- Optionnel : au démarrage, ui/app_flask.py appelle db.init_db() qui crée
-- déjà automatiquement la base et les tables ci-dessous si elles n'existent
-- pas. Ce script sert seulement si tu préfères tout créer toi-même via
-- phpMyAdmin (XAMPP) avant de lancer l'application, ou pour inspecter le
-- schéma exact.

CREATE DATABASE IF NOT EXISTS testforge
    CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

USE testforge;

CREATE TABLE IF NOT EXISTS users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(80) NOT NULL UNIQUE,
    email VARCHAR(255) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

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
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
