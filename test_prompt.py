# Script de vérification "à blanc" : teste que le prompt de correction
# contient bien la liste API + les symboles bannis, SANS appeler Ollama
# (donc quasi instantané, pas besoin d'attendre une vraie génération).
#
# À placer dans le dossier AutoUnitTestGenerator (à côté de generator.py)
# et lancer avec : python test_prompt.py

import sys
sys.path.insert(0, ".")
import generator as g

class_source = '''
package com.example.javamavenjunithelloworld;

public class Hello {
    private static final int DEFAULT_TIMES = 1;
    private int times = DEFAULT_TIMES;
    public Hello() {}
    public Hello(int times) { this.times = times; }
    public void setTimes(int times) { this.times = times; }
    public String sayHello() { return "Hello, World!"; }
}
'''

# Le texte d'erreur exact rencontré en conditions réelles
error_text = '''[ERROR] .../HelloSetTimesTest.java:[21,30] cannot find symbol
  symbol:   method getTimes()
  location: variable hello of type com.example.javamavenjunithelloworld.Hello
[ERROR] .../HelloSetTimesTest.java:[52,21] times has private access in com.example.javamavenjunithelloworld.Hello
'''

banned = g.extract_offending_symbols(error_text)
print("Symboles détectés comme invalides :", banned)

# On intercepte ask_ollama pour capturer le prompt final SANS vraiment
# appeler le modèle IA (pas de délai, pas besoin qu'Ollama tourne).
captured = {}


def fake_ask_ollama(prompt, model=None):
    captured["prompt"] = prompt
    return None


g.ask_ollama = fake_ask_ollama

g.correct_java_code(
    "public class HelloSetTimesTest {}",
    error_text,
    "HelloSetTimesTest",
    "com.example.javamavenjunithelloworld",
    class_source=class_source,
    class_name="Hello",
    banned_symbols=banned,
)

prompt = captured["prompt"]

print()
print("Liste API présente dans le prompt :", "EXHAUSTIVE list of public/protected members" in prompt)
print("Symboles bannis mentionnés :", "times" in prompt and "getTimes" in prompt)
print()
print("--- Extrait du prompt final ---")
start = prompt.find("EXHAUSTIVE")
end = prompt.find("Compilation error")
print(prompt[start:end])
