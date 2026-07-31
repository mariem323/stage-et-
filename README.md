# Générateur automatique de tests unitaires

## Objectif

Tester les capacités des modèles IA **open source** (via Ollama, en local) à
générer automatiquement des tests unitaires JUnit 5 pour du code Java, à
partir d'une analyse structurelle du code réalisée avec **JavaParser**.

## Architecture

```
Fichier(s) Java
      │
      ▼
JavaParser (Java / Maven, dossier java_parser_project/)
      │  → analyse le code source, extrait classes / méthodes / paramètres
      ▼
outputs/parsed_code.json
      │
      ▼
generator.py (Python)
      │  → construit un prompt par méthode
      │  → envoie le prompt à Ollama (modèle IA local)
      │  → reçoit un test JUnit 5 généré
      │  → nettoie / normalise le code Java reçu
      │  → sauvegarde le test dans src/test/java/
      │  → compile avec Maven (mvn test)
      │  → si échec de compilation : renvoie l'erreur à l'IA (jusqu'à 3 tentatives)
      ▼
explanation/explain.py (optionnel)
      │  → demande à l'IA d'expliquer en français chaque test généré
      ▼
comparison/compare_models.py (optionnel)
      │  → répète tout le pipeline avec plusieurs modèles Ollama
      │  → produit un tableau comparatif (taux de compilation, vitesse, ...)
      ▼
report.txt / outputs/comparison_report.md / outputs/explanations/
```

Le projet peut analyser :
- le projet d'exemple fourni (`java_parser_project/`, contient `Calculator.java`) ;
- **ou** n'importe quel dépôt Git Maven fourni en argument (clonage automatique,
  extraction des méthodes par expression régulière dans ce cas).

## Prérequis

- **Java 17+** et **Maven** installés et accessibles dans le PATH.
- **Python 3.10+**.
- **[Ollama](https://ollama.com)** installé et lancé en local (`ollama serve`),
  avec au moins un modèle téléchargé, par exemple :
  ```bash
  ollama pull qwen2.5-coder:7b
  ```

## Installation

```bash
python -m venv venv
source venv/bin/activate        # Windows : venv\Scripts\activate
pip install -r requirement.txt

cd java_parser_project
mvn compile
cd ..
```

## Utilisation

### 1. Analyse du fichier Java par JavaParser

Le module `java_parser_project/` (Java + Maven + JavaParser) analyse
`Calculator.java`, extrait les méthodes et écrit le résultat dans
`outputs/parsed_code.json` :

```bash
cd java_parser_project
mvn compile exec:java -Dexec.mainClass="Main"
cd ..
```

### 2. Génération des tests (pipeline principal)

Sur le projet d'exemple :

```bash
python generator.py
```

Sur un dépôt Git externe (clonage automatique dans un dossier temporaire,
analyse par regex, nettoyage du `pom.xml` pour ajouter JUnit 5 si absent) :

```bash
python generator.py https://github.com/utilisateur/projet-maven.git
```

Choisir un modèle Ollama précis (sinon `qwen2.5-coder:7b` par défaut) :

```bash
MODEL=codellama:7b python generator.py
```

### 3. Génération des tests + explications en français

```python
import generator
result = generator.run(generate_explanations=True)
```

Les explications sont écrites dans `outputs/explanations/<NomDuTest>.md`.

### 4. Comparatif de plusieurs modèles

```bash
python comparison/compare_models.py
```

Modifie la liste `DEFAULT_MODELS_TO_COMPARE` en haut du fichier selon les
modèles installés localement (`ollama list`). Le rapport comparatif est
écrit dans `outputs/comparison_report.md`.

### 5. Interface CLI (menu interactif)

```bash
python ui/interface.py
```

Propose un menu pour lancer la génération simple, sur un dépôt Git, avec
explications, ou lancer le comparatif de modèles, sans toucher au code.

## Où trouver les résultats

| Contenu | Emplacement |
|---|---|
| Tests JUnit 5 générés | `java_parser_project/src/test/java/` (ou `<dossier_cloné>/src/test/java/`) |
| Rapport de génération | `report.txt` (à la racine du projet analysé) |
| Explications des tests | `outputs/explanations/` |
| Comparatif des modèles | `outputs/comparison_report.md` |
| Analyse structurelle (JavaParser) | `outputs/parsed_code.json` |

## Structure du projet

```
AutoUnitTestGenerator/
├── ai/ollama_client.py        # Appel HTTP à l'API Ollama
├── parser/java_parser.py      # Lecture simple d'un fichier Java (Python)
├── java_parser_project/       # Analyse Java réelle via JavaParser (Maven)
├── generator.py                # Pipeline principal (génération + compilation + correction)
├── explanation/explain.py     # Explication des tests générés (IA)
├── comparison/compare_models.py  # Comparatif de plusieurs modèles Ollama
├── ui/interface.py            # Menu CLI
├── file_utils.py              # Lecture/écriture de fichiers
├── outputs/                   # JSON d'analyse, explications, rapport comparatif
└── requirement.txt            # Dépendances Python
```

## Détection intelligente du type d'échec (compilation vs assertion)

`mvn test` compile **et** exécute les tests : un échec peut donc venir soit
d'une vraie erreur de compilation, soit d'une assertion qui échoue alors que
le code compile très bien (typiquement une valeur attendue mal calculée par
l'IA, notamment sur des cas de bord avec overflow d'entiers).

Le pipeline distingue maintenant les deux cas (`diagnose_test_result()`) :
- **erreur de compilation** → le message d'erreur du compilateur est renvoyé
  à l'IA (`correct_java_code()`) ;
- **échec d'assertion** → le rapport Surefire (`target/surefire-reports/`)
  contenant la valeur attendue vs obtenue est renvoyé à l'IA via un prompt
  dédié (`correct_failing_assertions()`), qui lui demande explicitement de
  recalculer la bonne valeur plutôt que de "corriger" une syntaxe déjà
  correcte.

Si un test échoue encore après les 3 tentatives de correction, `report.txt`
liste chaque test restant en échec avec la raison diagnostiquée
(`compile_error` ou `assertion_failure`).

## Limites connues

- Le pipeline dépend de la disponibilité d'Ollama en local (`localhost:11434`) ;
  sans lui, la génération échoue silencieusement (retour `None`).
- Pour les dépôts Git externes, l'extraction des méthodes se fait par
  expression régulière (plus rapide à mettre en place mais moins fiable que
  JavaParser sur du code Java complexe : génériques imbriqués, annotations
  multi-lignes, etc.).
- La qualité des tests générés dépend directement du modèle IA utilisé — voir
  `outputs/comparison_report.md` pour une évaluation empirique.
- La boucle de correction automatique est limitée à 3 tentatives par test
  pour éviter les boucles infinies en cas d'erreur récurrente.

## Livrables du projet

- **Application** : ce dépôt (pipeline `generator.py` + interface `ui/interface.py`).
- **Documentation** : ce fichier `README.md`.
- **Comparatif des modèles** : `comparison/compare_models.py` → `outputs/comparison_report.md`.
