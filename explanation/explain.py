import os

from ai.ollama_client import ask_ollama
from file_utils import write_file


def explain_test(method, java_test_code, model=None):
    """
    Demande à l'IA d'expliquer en français ce que vérifie un test généré.

    method : dictionnaire décrivant la méthode testée (name, className, ...)
    java_test_code : code Java du test généré par generator.generate_tests()
    model : nom du modèle Ollama à utiliser (optionnel)

    Retourne le texte explicatif (str) ou None en cas d'échec.
    """

    prompt = f"""
Tu es un développeur Java senior.

Voici une méthode Java et le test unitaire JUnit 5 généré pour elle.

Méthode testée : {method["name"]}
Classe : {method["className"]}

Code du test :
{java_test_code}

Explique en français, en 3 à 5 phrases claires et sans jargon inutile :
- ce que chaque scénario de test (@Test) vérifie concrètement
- pourquoi ces scénarios ont été choisis (cas normal, limite, erreur, etc.)
- ce que signifierait un échec de ce test pour le code source

Ne donne aucun code, uniquement du texte explicatif en français.
"""

    return ask_ollama(prompt, model=model)


def save_explanation(test_class_name, explanation_text, output_dir):
    """
    Sauvegarde l'explication d'un test dans un fichier Markdown individuel,
    à côté des autres explications, dans output_dir.

    Retourne le chemin du fichier créé.
    """

    file_path = os.path.join(output_dir, f"{test_class_name}.md")

    content = f"# Explication : {test_class_name}\n\n{explanation_text.strip()}\n"

    write_file(file_path, content)

    return file_path


def build_global_explanation_report(tests_details, output_path):
    """
    Regroupe toutes les explications individuelles (déjà présentes dans
    tests_details, sous la clé "explanation") en un seul fichier Markdown
    lisible d'un coup, pratique pour une soutenance.

    tests_details : liste de dictionnaires renvoyée par generator.run()
                     (chaque élément doit contenir "test_class_name" et
                     "explanation")
    output_path : chemin du fichier Markdown à générer
    """

    lines = ["# Explications des tests unitaires générés\n"]

    for test in tests_details:

        explanation = test.get("explanation")

        lines.append(f"\n## {test['test_class_name']}\n")

        if explanation:

            lines.append(explanation.strip() + "\n")

        else:

            lines.append("_Explication non disponible pour ce test._\n")

    write_file(output_path, "\n".join(lines))

    return output_path


if __name__ == "__main__":

    # Petit exemple manuel : lance le pipeline complet avec explications
    # activées. Sert de test rapide du module en isolation.

    import generator

    result = generator.run(generate_explanations=True)

    print(f"{len(result['tests'])} test(s) traité(s), explications dans outputs/explanations/")
