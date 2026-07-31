import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import generator
from ai.ollama_client import MODEL, list_available_models
from comparison.compare_models import run_comparison, write_comparison_report
from explanation.explain import build_global_explanation_report


def print_menu():

    print("\n===== Générateur automatique de tests unitaires =====")
    print("1. Générer les tests (projet par défaut : java_parser_project)")
    print("2. Générer les tests pour un dépôt Git (URL)")
    print("3. Générer les tests + explications en français")
    print("4. Comparer plusieurs modèles Ollama")
    print("5. Quitter")


def choose_model():

    available = list_available_models()

    if available:

        print(f"\nModèles Ollama disponibles : {', '.join(available)}")

    choice = input(f"Modèle à utiliser (Entrée = {MODEL}) : ").strip()

    return choice or None


def run_default():

    model = choose_model()

    try:
        result = generator.run(project_url=None, model=model, generate_explanations=False)
        print_summary(result)
    except Exception as e:
        print(f"\n[ERROR] Une erreur est survenue lors de la generation : {e}")


def run_git_project():

    url = input("URL du dépôt Git à analyser : ").strip()

    if not url:

        print("URL vide, opération annulée.")

        return

    model = choose_model()

    try:
        result = generator.run(project_url=url, model=model, generate_explanations=False)
        print_summary(result)
    except Exception as e:
        print(f"\n[ERROR] Une erreur est survenue lors de la generation : {e}")


def run_with_explanations():

    model = choose_model()

    try:
        result = generator.run(project_url=None, model=model, generate_explanations=True)
        print_summary(result)

        explanations_path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "outputs", "explanations_summary.md"
        )

        build_global_explanation_report(result["tests"], explanations_path)

        print(f"Explications regroupées dans : {explanations_path}")
    except Exception as e:
        print(f"\n[ERROR] Une erreur est survenue lors de la generation avec explications : {e}")


def run_comparison_flow():

    print("Lancement de la comparaison sur les modèles configurés dans comparison/compare_models.py ...")

    try:
        results = run_comparison()
        report_path = write_comparison_report(results)
        print(f"\nRapport comparatif écrit dans : {report_path}")
    except Exception as e:
        print(f"\n[ERROR] Une erreur est survenue lors de la comparaison des modeles : {e}")


def print_summary(result):

    print("\n----- Résumé -----")
    print(f"Projet : {result['project_label']}")
    print(f"Modèle : {result['model']}")
    print(f"Méthodes trouvées : {result['method_count']}")
    print(f"Tests générés : {result['generated_count']}")
    print(f"Compilés du 1er coup : {result['compiled_first_try_count']}")
    print(f"Compilés après correction : {result['compiled_after_correction_count']}")
    print(f"Échecs : {result['failed_count']}")
    print(f"Compilation finale : {'OK' if result['compile_final_ok'] else 'ECHEC'}")
    print(f"Temps total : {result['duration']}s")
    print(f"Rapport détaillé : {result['report_path']}")


def main():

    while True:

        print_menu()

        choice = input("Choix : ").strip()

        if choice == "1":
            run_default()
        elif choice == "2":
            run_git_project()
        elif choice == "3":
            run_with_explanations()
        elif choice == "4":
            run_comparison_flow()
        elif choice == "5":
            print("Fin.")
            break
        else:
            print("Choix invalide, réessaie.")


if __name__ == "__main__":

    main()
