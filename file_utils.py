import os


def read_file(path):

    with open(path, "r", encoding="utf-8") as file:

        return file.read()


def write_file(path, content):

    directory = os.path.dirname(path)

    if directory:

        os.makedirs(directory, exist_ok=True)

    with open(path, "w", encoding="utf-8") as file:

        file.write(content)