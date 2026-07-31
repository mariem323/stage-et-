import requests

try:
    response = requests.post(
        "http://localhost:11434/api/generate",
        json={
            "model": "qwen2.5-coder:7b",
            "prompt": "Dis simplement : Bonjour depuis Ollama",
            "stream": False
        },
        timeout=60
    )

    print("Code HTTP :", response.status_code)

    if response.status_code == 200:
        data = response.json()

        print("\n===== Réponse de l'IA =====\n")
        print(data["response"])

    else:
        print("Erreur :", response.text)

except requests.exceptions.ConnectionError:
    print("Impossible de se connecter à Ollama.")

except Exception as e:
    print("Erreur :", e)