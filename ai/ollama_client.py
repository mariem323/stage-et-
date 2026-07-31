import requests


OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL = "qwen2.5-coder:7b"


def ask_ollama(prompt, model=None):
    """
    Envoie un prompt à Ollama et retourne la réponse texte du modèle.

    Le paramètre `model` permet d'appeler un modèle différent du modèle
    par défaut (utile pour comparer plusieurs modèles sur le même prompt).
    Si `model` n'est pas fourni, le modèle par défaut MODEL est utilisé.
    """

    selected_model = model if model else MODEL

    try:

        response = requests.post(
            OLLAMA_URL,
            json={
                "model": selected_model,
                "prompt": prompt,
                "stream": False,
            },
            timeout=180,
        )

        if response.status_code != 200:

            return None

        data = response.json()

        return data.get("response")

    except (requests.exceptions.ConnectionError, requests.exceptions.Timeout):

        return None

    except Exception:

        return None


def list_available_models():
    """
    Interroge Ollama pour récupérer la liste des modèles installés localement.
    Retourne une liste de noms de modèles (ex: ["qwen2.5-coder:7b", ...]).
    Retourne une liste vide si Ollama n'est pas accessible.
    """

    try:

        response = requests.get("http://localhost:11434/api/tags", timeout=10)

        if response.status_code != 200:

            return []

        data = response.json()

        return [model["name"] for model in data.get("models", [])]

    except Exception:

        return []
