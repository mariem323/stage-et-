import json
import os
import re
import subprocess
import sys
import tempfile
import time

from ai.ollama_client import MODEL, ask_ollama
from file_utils import read_file, write_file

# =====================================================
# Configuration
# =====================================================

BASE_DIR = os.path.dirname(__file__)
DEFAULT_PROJECT_DIR = os.path.join(BASE_DIR, "java_parser_project")
AST_PARSER_DIR = os.path.join(BASE_DIR, "java_parser_project")

MAVEN_COMMAND = "mvn.cmd" if os.name == "nt" else "mvn"


def log_info(message):

    print(f"[INFO] {message}")


def log_success(message):

    print(f"[SUCCESS] {message}")


def log_warning(message):

    print(f"[WARNING] {message}")


def log_error(message):

    print(f"[ERROR] {message}")


def read_text_file(file_path):

    return read_file(file_path)


def build_test_class_name(class_name, method_name):

    cleaned_method = re.sub(r'[^A-Za-z0-9_]', '', method_name)

    if cleaned_method:

        cleaned_method = cleaned_method[0].upper() + cleaned_method[1:]

    return f"{class_name}{cleaned_method}Test"


def clear_generated_java_files(root_directory):

    if not os.path.exists(root_directory):

        return

    for current_root, _, files in os.walk(root_directory):

        for file_name in files:

            if file_name.endswith(".java") or file_name.endswith(".java.failed"):

                os.remove(os.path.join(current_root, file_name))


def cleanup_old_cloned_projects():
    """
    Supprime tous les dossiers de projet temporaires cloned_project_* crees precedemment
    pour liberer de l'espace disque.
    """
    import shutil
    for name in os.listdir(BASE_DIR):
        if name.startswith("cloned_project_"):
            dir_path = os.path.join(BASE_DIR, name)
            if os.path.isdir(dir_path):
                try:
                    shutil.rmtree(dir_path)
                except Exception:
                    pass


def prepare_project(project_url):

    if not project_url:

        return DEFAULT_PROJECT_DIR

    clone_target = tempfile.mkdtemp(prefix="cloned_project_", dir=BASE_DIR)

    log_info(f"Clonage du dépôt: {project_url}")

    clone_result = subprocess.run(
        ["git", "-c", "http.sslVerify=false", "clone", project_url, clone_target],
        capture_output=True,
        text=True
    )

    if clone_result.returncode != 0:

        log_error("Impossible de cloner le dépôt Git.")
        log_error(clone_result.stderr.strip())
        raise RuntimeError("Clonage Git impossible")

    log_success("Dépôt cloné avec succès")

    sanitize_pom_for_testing(clone_target)

    return clone_target


def sanitize_pom_for_testing(project_dir):

    pom_path = os.path.join(project_dir, "pom.xml")

    if not os.path.exists(pom_path):

        return

    pom_content = read_file(pom_path)
    original_content = pom_content

    pom_content = re.sub(
        r'\s*<repositories>.*?<\/repositories>',
        '',
        pom_content,
        flags=re.DOTALL
    )

    pom_content = re.sub(
        r'\s*<pluginRepositories>.*?<\/pluginRepositories>',
        '',
        pom_content,
        flags=re.DOTALL
    )

    pom_content = re.sub(
        r'\s*<plugin>\s*<groupId>org\.eclipse\.xtend<\/groupId>.*?<\/plugin>',
        '',
        pom_content,
        flags=re.DOTALL
    )

    pom_content = re.sub(
        r'\s*<dependency>\s*<groupId>org\.eclipse\.xtend<\/groupId>.*?<\/dependency>',
        '',
        pom_content,
        flags=re.DOTALL
    )

    if 'junit-jupiter' not in pom_content:

        junit_dependency = (
            '    <dependency>\n'
            '      <groupId>org.junit.jupiter</groupId>\n'
            '      <artifactId>junit-jupiter</artifactId>\n'
            '      <version>5.10.2</version>\n'
            '      <scope>test</scope>\n'
            '    </dependency>\n'
        )
        pom_content = pom_content.replace('  <dependencies>\n', '  <dependencies>\n' + junit_dependency, 1)

    if 'maven-surefire-plugin' not in pom_content:

        surefire_plugin = (
            '      <plugin>\n'
            '        <groupId>org.apache.maven.plugins</groupId>\n'
            '        <artifactId>maven-surefire-plugin</artifactId>\n'
            '        <version>3.2.5</version>\n'
            '      </plugin>\n'
        )
        pom_content = pom_content.replace('    <plugins>\n', '    <plugins>\n' + surefire_plugin, 1)

    if pom_content != original_content:

        write_file(pom_path, pom_content)


def find_java_files(project_dir):

    source_root = os.path.join(project_dir, "src", "main", "java")

    java_files = []

    for root, _, files in os.walk(source_root):

        for file_name in files:

            if file_name.endswith(".java"):

                java_files.append(os.path.join(root, file_name))

    return java_files


def extract_package_name(content):

    match = re.search(r'^\s*package\s+([\w.]+)\s*;', content, re.MULTILINE)

    if match:

        return match.group(1)

    return ""


def extract_import_lines(content):
    """
    Récupère les imports du fichier source (hors JUnit, ajoutés séparément
    par normalize_java_output), pour que le test généré compile même s'il
    utilise des types comme Map/HashMap importés dans la classe testée.
    """

    imports = re.findall(r'^\s*import\s+[\w.*]+\s*;', content, re.MULTILINE)

    return [line.strip() for line in imports if "junit" not in line.lower()]


def extract_public_api_surface(class_source, class_name):
    """
    Extrait, depuis le code source complet, la liste EXHAUSTIVE des membres
    public/protected réellement appelables depuis un test externe : méthodes
    (avec leur signature) et champs.

    Pourquoi : donner tout le code source au modèle ne suffit pas toujours à
    l'empêcher d'halluciner un getter ou un champ qui n'existe pas (observé
    en pratique : il oscille entre plusieurs variantes toutes invalides,
    ex: accès direct à un champ privé, puis un getter inventé, puis à
    nouveau l'accès direct). Une liste blanche courte et déjà filtrée par le
    code est bien plus fiable qu'une relecture du modèle.
    """

    if not class_source:

        return []

    api = []

    constructor_pattern = re.compile(
        rf'(?m)^\s*(?:public|protected)\s+{re.escape(class_name)}\s*\(([^)]*)\)'
    )

    for match in constructor_pattern.finditer(class_source):

        params = match.group(1).strip()
        api.append(f"{class_name}({params})  [constructeur]")

    method_pattern = re.compile(
        r'(?m)^\s*(?:public|protected)\s+(?:static\s+)?(?:final\s+)?'
        r'([\w<>,\[\]\s?]+?)\s+([A-Za-z_]\w*)\s*\(([^)]*)\)'
    )

    for match in method_pattern.finditer(class_source):

        return_type = match.group(1).strip()
        name = match.group(2)
        params = match.group(3).strip()

        if name == class_name:

            # Déjà couvert par constructor_pattern ci-dessus (qui gère
            # correctement l'absence de type de retour) ; on l'ignore ici
            # pour ne pas produire une entrée dupliquée/mal formée.
            continue

        api.append(f"{return_type} {name}({params})")

    field_pattern = re.compile(
        r'(?m)^\s*(?:public|protected)\s+(?:static\s+)?(?:final\s+)?'
        r'([\w<>,\[\]]+)\s+([A-Za-z_]\w*)\s*[=;]'
    )

    for match in field_pattern.finditer(class_source):

        field_type = match.group(1).strip()
        name = match.group(2)

        api.append(f"{field_type} {name}  [champ]")

    seen = set()
    unique_api = []

    for item in api:

        if item not in seen:

            seen.add(item)
            unique_api.append(item)

    return unique_api


def extract_offending_symbols(error_text):
    """
    Extrait les noms d'identifiants pointés comme invalides par javac
    ("cannot find symbol", "has private access"), pour pouvoir les
    interdire explicitement dans la tentative de correction suivante et
    empêcher le modèle d'osciller entre deux variantes tout aussi
    invalides du même symbole (ex: le champ "times" puis un getter
    "getTimes()" inventé, en boucle).
    """

    if not error_text:

        return set()

    symbols = set()

    for match in re.finditer(r'symbol:\s+(?:method|variable)\s+([A-Za-z_]\w*)', error_text):

        symbols.add(match.group(1))

    for match in re.finditer(r'\b([A-Za-z_]\w*)\s+has private access', error_text):

        symbols.add(match.group(1))

    return symbols


def extract_class_name(content, file_path=None):

    # Une classe publique doit obligatoirement porter le même nom que son
    # fichier .java (règle du langage Java). C'est un ancrage fiable quand
    # un fichier contient plusieurs déclarations de type (enum, classes
    # package-private, etc.) : sans ça, une regex naïve peut associer une
    # méthode publique à la mauvaise classe (ex: un enum ou une classe de
    # données déclarée avant la vraie classe publique dans le même fichier).
    if file_path:

        expected_name = os.path.splitext(os.path.basename(file_path))[0]

        if re.search(rf'\bclass\s+{re.escape(expected_name)}\b', content):

            return expected_name

    match = re.search(r'\bclass\s+([A-Za-z_][A-Za-z0-9_]*)\b', content)

    if match:

        return match.group(1)

    return ""


def extract_methods_from_content(content, class_name, package_name, file_path):

    methods = []

    method_pattern = re.compile(
        r'(?m)^\s*(public|protected)\s+(static\s+)?([A-Za-z_][\w<>,\[\]\s?]*?)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(([^)]*)\)\s*(?:throws\s+[^{]+)?\{'
    )

    for match in method_pattern.finditer(content):

        return_type = match.group(3).strip()
        method_name = match.group(4).strip()
        parameters = match.group(5).strip()

        if method_name == class_name or method_name == "main":

            continue

        open_brace_index = content.find("{", match.end() - 1)

        if open_brace_index == -1:

            continue

        brace_count = 0

        end_index = None

        for index in range(open_brace_index, len(content)):

            character = content[index]

            if character == "{":

                brace_count += 1

            elif character == "}":

                brace_count -= 1

                if brace_count == 0:

                    end_index = index + 1

                    break

        if end_index is None:

            continue

        body = content[open_brace_index + 1:end_index - 1].strip()

        methods.append({
            "className": class_name,
            "packageName": package_name,
            "name": method_name,
            "returnType": return_type,
            "parameters": parameters,
            "body": body,
            "sourceFile": file_path,
        })

    return methods


def count_java_classes(project_dir):

    class_count = 0

    for java_file in find_java_files(project_dir):

        content = read_text_file(java_file)

        if extract_class_name(content, java_file):

            class_count += 1

    return class_count


def run_ast_parser(source_root, output_json_path):
    """
    Lance le vrai parseur AST (java_parser_project, basé sur JavaParser) sur
    un dossier source donné, et écrit le résultat dans output_json_path.

    Les chemins sont transmis par variables d'environnement plutôt que par
    arguments en ligne de commande : exec-maven-plugin découpe -Dexec.args
    sur les espaces, ce qui casse des chemins Windows contenant des espaces
    ou des parenthèses (ex: "AutoUnitTestGenerator (1)").

    Retourne True si l'exécution a réussi et a bien produit un fichier JSON,
    False sinon (l'appelant doit alors se replier sur l'analyse par regex).
    """

    if not os.path.isdir(AST_PARSER_DIR):

        return False

    env = os.environ.copy()
    env["AST_SOURCE_ROOT"] = source_root
    env["AST_OUTPUT_PATH"] = output_json_path

    try:

        result = subprocess.run(
            [
                MAVEN_COMMAND, "-q", "compile", "exec:java",
                "-Dmaven.resolver.transport=wagon",
                "-Dmaven.wagon.http.ssl.insecure=true",
                "-Dmaven.wagon.http.ssl.allowall=true",
                "-Dmaven.wagon.http.ssl.ignore.validity.dates=true"
            ],
            cwd=AST_PARSER_DIR,
            env=env,
            capture_output=True,
            text=True,
            timeout=180,
        )

    except Exception as exc:

        log_warning(f"Analyseur AST indisponible ({exc}), repli sur l'analyse par regex.")

        return False

    if result.returncode != 0:

        log_warning("L'analyseur AST (JavaParser) a échoué, repli sur l'analyse par regex.")

        error_tail = (result.stderr or result.stdout or "").strip()

        if error_tail:

            log_warning(error_tail[-800:])

        return False

    return os.path.exists(output_json_path)


def load_methods(project_dir, project_url):

    if project_url:

        source_root = os.path.join(project_dir, "src", "main", "java")
        ast_output_path = os.path.join(project_dir, "ast_parsed_code.json")

        if os.path.isdir(source_root):

            if run_ast_parser(source_root, ast_output_path):

                try:

                    raw_methods = json.loads(read_file(ast_output_path))

                    ast_methods = []

                    for raw in raw_methods:

                        ast_methods.append({
                            "className": raw.get("className"),
                            "packageName": raw.get("packageName", ""),
                            "name": raw.get("name"),
                            "returnType": raw.get("returnType"),
                            "parameters": raw.get("parameters", []),
                            "body": raw.get("body", ""),
                            "sourceFile": raw.get("sourceFile"),
                            "sourceImports": raw.get("sourceImports", []),
                            "classSource": raw.get("classSource", ""),
                        })

                    if ast_methods:

                        log_success(
                            f"Analyse AST (JavaParser) : {len(ast_methods)} méthode(s) trouvée(s)"
                        )

                        return ast_methods

                    log_warning(
                        "L'analyseur AST n'a trouvé aucune méthode publique/protégée, "
                        "repli sur l'analyse par regex."
                    )

                except Exception as exc:

                    log_warning(
                        f"JSON de l'analyseur AST illisible ({exc}), repli sur l'analyse par regex."
                    )

        # Repli : analyse par regex (moins robuste sur les cas complexes,
        # mais ne dépend pas de Maven/JavaParser étant disponibles).
        methods = []

        for java_file in find_java_files(project_dir):

            content = read_text_file(java_file)
            package_name = extract_package_name(content)
            class_name = extract_class_name(content, java_file)
            source_imports = extract_import_lines(content)

            if not class_name:

                continue

            file_methods = extract_methods_from_content(content, class_name, package_name, java_file)

            for method in file_methods:
                method["sourceImports"] = source_imports
                method["classSource"] = content

            methods.extend(file_methods)

        return methods

    json_path = os.path.join(BASE_DIR, "outputs", "parsed_code.json")

    if not os.path.exists(json_path):

        raise RuntimeError("parsed_code.json introuvable")

    try:

        return json.loads(read_file(json_path))

    except Exception as error:

        raise RuntimeError(f"Impossible de lire le JSON: {error}") from error


def clean_java_code(code):
    # 1. Tenter d'extraire le code d'un bloc de code markdown
    match = re.search(r'```(?:java)?\s*(.*?)\s*```', code, re.DOTALL | re.IGNORECASE)
    if match:
        code = match.group(1)

    code = code.strip()

    # 2. Trouver le debut du code Java utile (package, import, annotations ou declaration de classe)
    start_keywords = [r'\bpackage\b', r'\bimport\b', r'@[A-Za-z_]', r'\bclass\b', r'\bpublic\s+class\b']
    first_index = len(code)
    for kw in start_keywords:
        m = re.search(kw, code)
        if m and m.start() < first_index:
            first_index = m.start()

    if first_index < len(code):
        code = code[first_index:]
    else:
        if "class" not in code:
            return ""

    # 3. Trouver la fin de la classe en faisant correspondre les accolades
    class_start_match = re.search(r'\b(?:public\s+)?class\s+\w+', code)
    if not class_start_match:
        return code

    class_start_idx = class_start_match.start()
    brace_index = code.find("{", class_start_idx)
    if brace_index == -1:
        return code

    brace_count = 0
    end_index = None

    for index in range(brace_index, len(code)):
        character = code[index]
        if character == "{":
            brace_count += 1
        elif character == "}":
            brace_count -= 1
            if brace_count == 0:
                end_index = index + 1
                break

    if end_index is not None:
        code = code[:end_index]

    return code


def normalize_java_output(raw_output, expected_class_name, package_name, extra_imports=None):

    java_code = clean_java_code(raw_output)

    if not java_code:

        return None

    # Normalise le nom de la classe en "public class ExpectedClassName"
    java_code = re.sub(
        r'\b(?:public\s+)?class\s+\w+',
        f'public class {expected_class_name}',
        java_code,
        count=1
    )

    # Imports explicites plutot qu'un wildcard "import org.junit.jupiter.api.*;" :
    # en Java, un import EXPLICITE l'emporte sur une classe du même package en
    # cas de collision de nom, alors qu'un import WILDCARD s'efface devant elle.
    imports = [
        "import org.junit.jupiter.api.Test;",
        "import org.junit.jupiter.api.BeforeEach;",
        "import org.junit.jupiter.api.AfterEach;",
        "import org.junit.jupiter.api.BeforeAll;",
        "import org.junit.jupiter.api.AfterAll;",
        "import org.junit.jupiter.api.DisplayName;",
        "import org.junit.jupiter.api.Nested;",
        "import org.junit.jupiter.api.Disabled;",
        "import static org.junit.jupiter.api.Assertions.*;",
    ]

    # Extraire tous les imports du code genere par le LLM pour les dedoublonner
    llm_imports = re.findall(r'^\s*import\s+(?:static\s+)?[\w.*]+\s*;', java_code, re.MULTILINE)
    for imp in llm_imports:
        imp_clean = imp.strip()
        if imp_clean not in imports:
            imports.append(imp_clean)

    # Nettoyer les imports et la declaration de package existants dans java_code
    java_code = re.sub(r'^\s*import\s+(?:static\s+)?[\w.*]+\s*;\s*', '', java_code, flags=re.MULTILINE)
    java_code = re.sub(r'^\s*package\s+[\w.]+;\s*', '', java_code, flags=re.MULTILINE)

    # Ajoute les imports du fichier source teste (ex: java.util.Map)
    for import_line in (extra_imports or []):
        if import_line not in imports:
            imports.append(import_line)

    package_line = f"package {package_name};\n\n" if package_name else ""

    return package_line + "\n".join(imports) + "\n\n" + java_code


def can_save_java_code(java_code):

    return bool(java_code and "public class" in java_code)


def generate_tests(method, model=None):

    class_name = method["className"]
    package_name = method.get("packageName", "")
    class_source = method.get("classSource")

    test_class = build_test_class_name(class_name, method["name"])

    if class_source:
        class_context = f"""
Full source code of the class under test (this is the ONLY class API you
may use — do not assume any method, field, getter or constructor exists
unless it literally appears below):

{class_source}
"""
    else:
        class_context = f"""
Method name:
{method["name"]}

Return type:
{method["returnType"]}

Parameters:
{method["parameters"]}

Method body:
{method["body"]}
"""

    api_surface = extract_public_api_surface(class_source, class_name) if class_source else []

    api_block = ""

    if api_surface:

        api_list = "\n".join(f"  - {item}" for item in api_surface)

        api_block = f"""
EXHAUSTIVE list of public/protected members of {class_name} (computed by
static analysis, not by you — nothing else exists, no other getter,
setter, or field, even if it would seem logical for one to exist):
{api_list}

If you need to verify the effect of a member NOT in this list (e.g. a
private field), do it indirectly through one of the members listed above
that exposes its effect (a getter if one is listed, or another public
method whose observable output depends on it). If no such indirect path
exists, do not write an assertion about that member at all.
"""

    prompt = f"""
You are a senior Java developer.

Generate a valid JUnit 5 test class for the method "{method["name"]}" of the
following Java class.

Target class:
{class_name}

Package:
{package_name}
{class_context}{api_block}
Requirements:

- Use only JUnit 5
- Generate one public test class only
- Class name must be {test_class}
- Add all required imports
- Use the existing {class_name} class
- Instantiate the class if the method is not static
- Only call constructors, methods and fields that literally appear in the
  class source above. Do not invent getters, setters, or any other member.
- Do not use Mockito or any other mocking framework, unless a mocking
  library is visibly imported in the class source above. Test the real
  object directly.
- This is JUnit 5 (org.junit.jupiter.api). The @Test annotation has NO
  "expected" attribute in JUnit 5 (that syntax only exists in JUnit 4). To
  test that an exception is thrown, use assertThrows(ExceptionType.class,
  () -> ...) instead of @Test(expected = ...).
- Add an explicit import for every standard Java library type you use
  that is not java.lang (e.g. java.util.List, java.io.ByteArrayOutputStream).
  Do not assume a type is already imported just because it is common.
- Write one @Test method per scenario
- Use assertEquals when appropriate
- Use assertThrows when appropriate
- Cover positive, negative, zero, and boundary values when possible
- Include only the imports needed for the generated code
- Do not add helper methods unless strictly necessary
- Do not write comments
- Do not use Markdown
- Return only compilable Java source code
- Do not write explanations

Important about correctness of expected values:

- Before writing each assertEquals, compute the expected value step by step
  and double-check the arithmetic; a wrong expected value makes the test
  fail even though the code compiles.
- Java int arithmetic overflows silently (wraps around) and does NOT throw
  an exception. Do not assert that an operation throws on overflow, and do
  not guess the wrapped value unless you compute it exactly; prefer testing
  overflow-safe boundary values instead (e.g. values close to but not
  exceeding Integer.MAX_VALUE / Integer.MIN_VALUE) when unsure.
- Do not pass Java constant expressions like "Integer.MAX_VALUE" or "Integer.MIN_VALUE"
  as string arguments to methods that parse them as numbers. Instead, use their literal string
  values (e.g. use "2147483647" instead of "Integer.MAX_VALUE").
- If the return type is a primitive (int, long, double...), assert with a
  literal of the exact matching type (do not mix int and long literals).
"""

    response_text = ask_ollama(prompt, model=model)

    if response_text is None:

        return None

    if "class" not in response_text:

        log_error("Erreur de génération")

        return None

    return normalize_java_output(response_text, test_class, package_name, extra_imports=method.get("sourceImports"))


def compile_tests(project_dir):

    result = subprocess.run(
        [
            MAVEN_COMMAND, "test",
            "-Dmaven.resolver.transport=wagon",
            "-Dmaven.wagon.http.ssl.insecure=true",
            "-Dmaven.wagon.http.ssl.allowall=true",
            "-Dmaven.wagon.http.ssl.ignore.validity.dates=true"
        ],
        cwd=project_dir,
        capture_output=True,
        text=True
    )

    if result.returncode != 0:

        if result.stdout.strip():

            log_error(result.stdout.strip())

        if result.stderr.strip():

            log_error(result.stderr.strip())

    return result


def read_surefire_report(project_dir, test_class_name, package_name=""):
    """
    Lit le rapport texte généré par Surefire pour une classe de test donnée.

    Important : Maven Surefire nomme ses rapports texte avec le nom de
    classe COMPLET (avec le package), ex: target/surefire-reports/
    com.AppCalculateTest.txt — et non AppCalculateTest.txt. Sans le
    package en préfixe, le fichier n'est jamais trouvé, et un vrai échec
    d'assertion est alors (à tort) traité comme une erreur de compilation.

    Retourne le contenu du rapport, ou une chaîne vide s'il n'existe pas.
    """

    qualified_name = f"{package_name}.{test_class_name}" if package_name else test_class_name

    report_path = os.path.join(
        project_dir, "target", "surefire-reports", f"{qualified_name}.txt"
    )

    if not os.path.exists(report_path):

        return ""

    try:

        return read_file(report_path)

    except Exception:

        return ""


def diagnose_test_result(result, project_dir, test_class_name, package_name=""):
    """
    Détermine si un échec de `mvn test` vient d'une vraie erreur de
    compilation ou d'un échec d'assertion (le code compile mais un test
    renvoie une valeur différente de celle attendue).

    Retourne un dictionnaire {"type": "ok" | "compile_error" | "assertion_failure",
    "details": str} où `details` contient le message utile à transmettre à l'IA.
    """

    if result.returncode == 0:

        return {"type": "ok", "details": ""}

    combined_output = f"{result.stdout}\n{result.stderr}"

    compile_error_markers = (
        "COMPILATION ERROR",
        "cannot find symbol",
        "class, interface, or enum expected",
        "package does not exist",
        "reached end of file while parsing",
    )

    if any(marker in combined_output for marker in compile_error_markers):

        return {"type": "compile_error", "details": combined_output}

    surefire_report = read_surefire_report(project_dir, test_class_name, package_name)

    if surefire_report:

        return {"type": "assertion_failure", "details": surefire_report}

    # Par défaut (impossible de distinguer clairement), on retombe sur le
    # comportement précédent : on traite comme une erreur de compilation.
    return {"type": "compile_error", "details": combined_output}


def correct_java_code(java_code, error, expected_class_name, package_name, model=None, extra_imports=None, class_source=None, class_name=None, banned_symbols=None):

    class_context = (
        f"\nFull source code of the class under test (the ONLY members you may "
        f"use):\n\n{class_source}\n"
        if class_source else ""
    )

    api_surface = extract_public_api_surface(class_source, class_name) if class_source and class_name else []

    api_block = ""

    if api_surface:

        api_list = "\n".join(f"  - {item}" for item in api_surface)

        api_block = f"""
EXHAUSTIVE list of public/protected members you are allowed to call
(computed by static analysis — nothing else exists):
{api_list}
"""

    banned_block = ""

    if banned_symbols:

        banned_list = ", ".join(sorted(banned_symbols))

        banned_block = f"""
These identifiers have ALREADY been confirmed invalid or inaccessible by
the compiler in previous attempts: {banned_list}
Do NOT use them again, in ANY form (not the field itself, not a getter,
not a setter, not any renamed variant). If an assertion depends on one of
them, remove that assertion or rewrite the test to check something else
that is actually accessible.
"""

    prompt = f"""
The following JUnit test does not compile.
{class_context}{api_block}{banned_block}
Compilation error:

{error}

Current code:

{java_code}

Correct the code so that it compiles. Only call constructors, methods and
fields that literally appear in the class source above (if provided). Do
not use Mockito or any mocking framework unless it is visibly imported in
the class source. This is JUnit 5: never use @Test(expected = ...), which
is JUnit 4 syntax; use assertThrows(...) instead. Add an explicit import
for every standard Java library type used that is not java.lang.

Return only Java.
"""

    response_text = ask_ollama(prompt, model=model)

    if response_text is None:

        return None

    if "class" not in response_text:

        log_error("Erreur de génération")

        return None

    return normalize_java_output(response_text, expected_class_name, package_name, extra_imports=extra_imports)


def correct_failing_assertions(java_code, failure_details, expected_class_name, package_name, model=None, extra_imports=None, class_source=None):
    """
    Corrige un test qui COMPILE mais dont une ou plusieurs assertions
    échouent (valeur attendue incorrecte). Contrairement à
    correct_java_code(), le prompt précise explicitement qu'il ne s'agit
    pas d'une erreur de compilation, pour éviter que le modèle ne "corrige"
    la syntaxe au lieu de recalculer la bonne valeur attendue.
    """

    prompt = f"""
The following JUnit test COMPILES successfully, but one or more assertions
fail at runtime: the expected value written in the test does not match the
actual value returned by the method under test.

Test failure report (expected vs actual):

{failure_details}

Current test code:

{java_code}

Fix ONLY the incorrect expected values (or remove/replace assertions based
on a wrong assumption, e.g. about integer overflow behaviour). Do not
change the tested method, do not rename anything, keep every other test
scenario unchanged. Java int/long arithmetic overflows silently (wraps
around), it never throws an exception.
If a string argument passed to a parsed numeric parameter contains a Java constant expression 
(e.g., "Integer.MAX_VALUE"), replace it with its literal string value (e.g., "2147483647").

Return only the corrected, complete Java source code for the test class.
"""

    response_text = ask_ollama(prompt, model=model)

    if response_text is None:

        return None

    if "class" not in response_text:

        log_error("Erreur de génération")

        return None

    return normalize_java_output(response_text, expected_class_name, package_name, extra_imports=extra_imports)


# =====================================================
# Pipeline complet
# =====================================================

def run(project_url=None, model=None, generate_explanations=False, verbose=True):
    """
    Exécute le pipeline complet : analyse -> génération des tests -> compilation
    -> correction automatique -> (optionnel) explication des tests -> rapport.

    Retourne un dictionnaire de statistiques et le détail de chaque test généré,
    réutilisable par comparison/compare_models.py et ui/interface.py.
    """

    used_model = model if model else MODEL

    project_label = project_url if project_url else "java_parser_project"

    cleanup_old_cloned_projects()

    project_dir = prepare_project(project_url)

    output_folder = os.path.join(project_dir, "src", "test", "java")
    report_path = os.path.join(project_dir, "report.txt")

    os.makedirs(output_folder, exist_ok=True)

    start = time.time()

    methods = load_methods(project_dir, project_url)
    java_file_count = len(find_java_files(project_dir))
    java_class_count = count_java_classes(project_dir)

    if verbose:
        log_info(f"Analyse du projet: {len(methods)} méthode(s) trouvée(s)")
        log_info(f"Modèle utilisé: {used_model}")
        log_info("Génération du test")

    generated = 0
    generated_tests_count = 0
    corrected_tests_count = 0
    failed_count = 0
    tests_details = []

    clear_generated_java_files(output_folder)

    for i, method in enumerate(methods, start=1):

        if verbose:
            log_info(f"Génération du test {i}/{len(methods)}: {method['name']}")

        java = generate_tests(method, model=used_model)

        if java is None:

            if verbose:
                log_error("Erreur de génération")

            failed_count += 1
            continue

        package_name = method.get("packageName", "")
        test_class_name = build_test_class_name(method["className"], method["name"])

        if package_name:

            package_path = os.path.join(*package_name.split("."))

            test_directory = os.path.join(output_folder, package_path)

        else:

            test_directory = output_folder

        os.makedirs(test_directory, exist_ok=True)

        file_name = os.path.join(test_directory, f"{test_class_name}.java")

        if not can_save_java_code(java):

            if verbose:
                log_error("Erreur de génération")

            failed_count += 1
            continue

        write_file(file_name, java)

        if verbose:

            if os.path.exists(file_name):
                log_success("Test créé")
            else:
                log_error("Fichier absent")

            if os.path.getsize(file_name) == 0:
                log_error("Fichier vide")
            else:
                log_success("Fichier non vide")

            content = read_file(file_name)

            if "class" in content:
                log_info("Classe trouvée")
            else:
                log_error("Classe absente")

            if test_class_name in content:
                log_success("Nom correct")
            else:
                log_error("Nom incorrect")

            log_success(f"Sauvegardé: {file_name}")

        compiled_first_try = False
        compiled_after_correction = False

        result = compile_tests(project_dir)

        if result.returncode == 0:

            generated_tests_count += 1
            compiled_first_try = True

        attempt = 0
        last_failure_type = None
        banned_symbols = set()

        while result.returncode != 0 and attempt < 3:

            diagnosis = diagnose_test_result(result, project_dir, test_class_name, package_name)
            last_failure_type = diagnosis["type"]

            if diagnosis["type"] == "assertion_failure":

                if verbose:
                    log_warning("Échec d'assertion détecté (le code compile, la valeur attendue est fausse)")

                corrected_java = correct_failing_assertions(
                    java, diagnosis["details"], test_class_name, package_name,
                    model=used_model, extra_imports=method.get("sourceImports"),
                    class_source=method.get("classSource"),
                )

            else:

                if verbose:
                    log_warning("Erreur de compilation détectée")

                banned_symbols |= extract_offending_symbols(diagnosis["details"])

                corrected_java = correct_java_code(
                    java, diagnosis["details"], test_class_name, package_name,
                    model=used_model, extra_imports=method.get("sourceImports"),
                    class_source=method.get("classSource"), class_name=method.get("className"),
                    banned_symbols=banned_symbols,
                )

            if corrected_java is None:

                break

            if not can_save_java_code(corrected_java):

                if verbose:
                    log_error("Erreur de génération")

                break

            write_file(file_name, corrected_java)

            java = corrected_java

            result = compile_tests(project_dir)

            if result.returncode == 0:

                corrected_tests_count += 1
                compiled_after_correction = True

            attempt += 1

            if verbose:

                if result.returncode == 0:
                    log_success("Compilation et tests réussis")
                else:
                    log_warning(f"Nouvelle tentative de correction ({attempt}/3)")

        final_success = compiled_first_try or compiled_after_correction

        if not final_success:

            # Un test qui n'a jamais réussi à compiler reste, tel quel, un
            # fichier .java dans src/test/java : Maven recompile tout ce
            # dossier à chaque test suivant, donc ce fichier cassé ferait
            # échouer la compilation de TOUS les tests générés après lui,
            # même ceux qui seraient par ailleurs corrects. On le renomme
            # en .java.failed (Maven ignore cette extension) pour l'isoler,
            # tout en gardant son contenu consultable pour le débogage.
            failed_file_name = file_name + ".failed"

            try:

                if os.path.exists(file_name):
                    os.replace(file_name, failed_file_name)

                if verbose:
                    log_warning(
                        f"Test isolé après échec définitif : {os.path.basename(failed_file_name)}"
                    )

            except OSError:

                pass

        generated += 1

        tests_details.append({
            "method": method,
            "test_class_name": test_class_name,
            "package_name": package_name,
            "file_path": file_name,
            "code": java,
            "compiled": compiled_first_try or compiled_after_correction,
            "compiled_first_try": compiled_first_try,
            "compiled_after_correction": compiled_after_correction,
            "last_failure_type": last_failure_type,
        })

    if verbose:
        log_info("Génération terminée")
        log_info(f"{generated}/{len(methods)} fichiers générés")

    final_result = compile_tests(project_dir)

    end = time.time()
    duration = round(end - start, 2)

    if generate_explanations:

        from explanation.explain import explain_test, save_explanation

        explanations_folder = os.path.join(BASE_DIR, "outputs", "explanations")

        for test in tests_details:

            explanation_text = explain_test(test["method"], test["code"], model=used_model)

            if explanation_text:

                save_explanation(test["test_class_name"], explanation_text, explanations_folder)
                test["explanation"] = explanation_text

                if verbose:
                    log_success("Explication générée")

            else:

                test["explanation"] = None

                if verbose:
                    log_warning("Explication non générée")

    report_lines = [
        f"Projet analysé : {project_label}\n",
        f"Projet Git analysé : {'Oui' if project_url else 'Non'}\n",
        f"Nombre de fichiers : {java_file_count}\n",
        f"Nombre de classes : {java_class_count}\n",
        f"Nombre de méthodes : {len(methods)}\n",
        f"Nombre de tests générés : {generated_tests_count}\n",
        f"Nombre de tests corrigés : {corrected_tests_count}\n",
        f"Nombre d'échecs : {failed_count}\n",
    ]

    if final_result.returncode == 0:
        report_lines.append("Compilation : OK\n")
    else:
        report_lines.append("Compilation : ECHEC\n")

        still_failing = [t for t in tests_details if not t["compiled"]]

        if still_failing:

            report_lines.append(f"Tests encore en échec après correction : {len(still_failing)}\n")

            for test in still_failing:

                reason = test["last_failure_type"] or "inconnu"
                report_lines.append(f"  - {test['test_class_name']} (raison : {reason})\n")

    report_lines.append(f"Temps total : {duration} secondes\n")
    report_lines.append(f"Modèle IA utilisé : {used_model}\n")
    report_lines.append(f"Date : {time.strftime('%Y-%m-%d %H:%M:%S')}\n")

    write_file(report_path, "".join(report_lines))

    if verbose:

        if final_result.returncode == 0:
            log_success("Compilation réussie")
        else:
            log_error("Compilation impossible")

    return {
        "project_label": project_label,
        "project_url": project_url,
        "project_dir": project_dir,
        "model": used_model,
        "java_file_count": java_file_count,
        "java_class_count": java_class_count,
        "method_count": len(methods),
        "generated_count": generated,
        "compiled_first_try_count": sum(1 for t in tests_details if t["compiled_first_try"]),
        "compiled_after_correction_count": sum(1 for t in tests_details if t["compiled_after_correction"]),
        "failed_count": failed_count,
        "compile_final_ok": final_result.returncode == 0,
        "duration": duration,
        "tests": tests_details,
        "report_path": report_path,
    }


# =====================================================
# Point d'entrée en ligne de commande
# =====================================================

if __name__ == "__main__":

    cli_project_url = os.environ.get("PROJECT_URL", "").strip()

    if len(sys.argv) > 1 and not cli_project_url:
        cli_project_url = sys.argv[1].strip()

    cli_model = os.environ.get("MODEL", "").strip() or None

    run(project_url=cli_project_url or None, model=cli_model, generate_explanations=False)