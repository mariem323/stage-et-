"""
Démo rapide du module parser/java_parser.py (lecture simple d'un fichier
Java en Python). Pour l'analyse structurelle complète (classes, méthodes,
paramètres), voir java_parser_project/ qui utilise JavaParser.
"""

from parser.java_parser import read_java_file

file_path = "../commons-lang/src/main/java/org/apache/commons/lang3/Range.java"
content = read_java_file(file_path)

print("===== Contenu du fichier Java =====")
print(content)
