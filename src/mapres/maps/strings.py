from mapres.datamap import datamap
from mapres.text import to_text


@datamap.paren_dollars.callable(namespace='strings')
class StringMap:
    def upper(self, value: str) -> str:
        return to_text(value).upper()

    def lower(self, value: str) -> str:
        return to_text(value).lower()

    def title(self, value: str) -> str:
        return to_text(value).title()

    def capitalize(self, value: str) -> str:
        return to_text(value).capitalize()

    def trim(self, value: str) -> str:
        return to_text(value).strip()


strings = StringMap()
