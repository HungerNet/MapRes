from mapres.datamap import datamap


@datamap.paren_dollars.callable(namespace='strings')
class StringMap:
    def upper(self, value: str) -> str:
        return str(value).upper()

    def lower(self, value: str) -> str:
        return str(value).lower()

    def title(self, value: str) -> str:
        return str(value).title()

    def capitalize(self, value: str) -> str:
        return str(value).capitalize()

    def trim(self, value: str) -> str:
        return str(value).strip()


strings = StringMap()