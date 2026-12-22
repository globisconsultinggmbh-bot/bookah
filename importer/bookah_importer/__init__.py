"""Bookah Profile Importer."""

__version__ = "0.1.0"


class ImportFehler(Exception):
    """Ein Datensatz oder Paket kann nicht übernommen werden. Die Texte sind für Admins gedacht."""

    def __init__(self, *messages: str):
        super().__init__(" ".join(messages))
        self.messages = list(messages)
