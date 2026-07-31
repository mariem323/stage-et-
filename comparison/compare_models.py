import os
import time

import generator
from ai.ollama_client import list_available_models
from file_utils import write_file

# =====================================================
# Configuration
# =====================================================

BASE_DIR = os.path.dirname(os.path.dirname(__file__))

# Modèles à comparer par défaut. Modifie cette liste selon les modèles
# que tu as installés en local avec `ollama pull <modele>`.
DEFAULT_MODELS_TO_COMPARE = [
    "qwen2.5-coder:7b",
    "codellama:7b",
    "deepseek-coder:6.7b",
]

REPORT_PATH = os.path.join(BASE_DIR, "outputs", "comparison_report.md")


def log_info(message):

    print(f"[INFO] {message}")


def log_warning(message):

    print(f"[WARNING] {message}")


def check_models_availability(models):
    """
    Vérifie quels modèles demandés sont réellement installés dans Ollama.
    Retourne (modeles_disponibles, modeles_manquants).
    """

    installed = list_available_models()

    if not installed:

        log_warning("Impossible de récupérer la liste des modèles Ollama (Ollama est-il lancé ?)")

        return models, []

    available = [m for m in models if m in installed]
    missing = [m for m in models if m not in installed]

    return available, missing


def average_test_length(tests_details):

    if not tests_details:

        return 0

    total_chars = sum(len(t["code"]) for t in tests_details if t.get("code"))

    return round(total_chars / len(tests_details))


def average_assertions_per_test(tests_details):

    if not tests_details:

        return 0

    total_assertions = 0

    for test in tests_details:

        code = test.get("code") or ""
        total_assertions += code.count("assert")

    return round(total_assertions / len(tests_details), 2)


def run_comparison(project_url=None, models=None):
    """
    Lance le pipeline complet (generator.run) pour chaque modèle, sur le
    même projet Java, et collecte des statistiques comparables.

    Retourne la liste des résultats bruts (un par modèle).
    """

    models_to_test = models if models else DEFAULT_MODELS_TO_COMPARE

    available_models, missing_models = check_models_availability(models_to_test)

    for missing in missing_models:

        log_warning(f"Modèle non installé, ignoré : {missing} (utilise `ollama pull {missing}`)")

    if not available_models:

        raise RuntimeError("Aucun des modèles demandés n'est disponible dans Ollama.")

    all_results = []

    for model in available_models:

        log_info(f"===== Comparaison : modèle {model} =====")

        start = time.time()

        result = generator.run(project_url=project_url, model=model, generate_explanations=False, verbose=True)

        result["comparison_duration"] = round(time.time() - start, 2)
        result["avg_test_length_chars"] = average_test_length(result["tests"])
        result["avg_assertions_per_test"] = average_assertions_per_test(result["tests"])

        all_results.append(result)

    return all_results


def write_comparison_report(results, output_path=REPORT_PATH):
    """
    Produit un tableau Markdown comparant les modèles testés, plus une
    courte analyse automatique (meilleur taux de compilation, plus rapide).
    """

    lines = ["# Comparatif des modèles Ollama pour la génération de tests unitaires\n"]

    lines.append(f"\nProjet analysé : {results[0]['project_label']}\n")
    lines.append(f"Nombre de méthodes testées : {results[0]['method_count']}\n")

    lines.append(
        "\n| Modèle | Tests générés | Compilés du 1er coup | "
        "Compilés après correction | Échecs | Longueur moy. (car.) | "
        "Assertions moy./test | Temps total |\n"
    )
    lines.append("|---|---|---|---|---|---|---|---|\n")

    for result in results:

        lines.append(
            f"| {result['model']} "
            f"| {result['generated_count']} "
            f"| {result['compiled_first_try_count']} "
            f"| {result['compiled_after_correction_count']} "
            f"| {result['failed_count']} "
            f"| {result['avg_test_length_chars']} "
            f"| {result['avg_assertions_per_test']} "
            f"| {result['comparison_duration']}s |\n"
        )

    # Analyse automatique simple
    best_compilation = max(
        results,
        key=lambda r: r["compiled_first_try_count"] + r["compiled_after_correction_count"]
    )
    fastest = min(results, key=lambda r: r["comparison_duration"])

    lines.append("\n## Analyse\n")
    lines.append(
        f"\n- **Meilleur taux de compilation** : `{best_compilation['model']}` "
        f"({best_compilation['compiled_first_try_count'] + best_compilation['compiled_after_correction_count']}"
        f"/{best_compilation['method_count']} tests compilés au total).\n"
    )
    lines.append(f"- **Modèle le plus rapide** : `{fastest['model']}` ({fastest['comparison_duration']}s au total).\n")
    lines.append(
        "\n_Complète cette section avec ton analyse qualitative : lisibilité du code généré, "
        "pertinence des scénarios de test couverts (positif/négatif/limite), etc._\n"
    )

    write_file(output_path, "".join(lines))

    return output_path


if __name__ == "__main__":

    comparison_results = run_comparison()

    report_file = write_comparison_report(comparison_results)

    log_info(f"Rapport comparatif écrit dans : {report_file}")
