from mapres.datamap import datamap


@datamap.braces.callable(namespace='strings')
class StringMap:
    def upper(self, value: str) -> str:
        return value.upper()

    def lower(self, value: str) -> str:
        return value.lower()

    def title(self, value: str) -> str:
        return value.title()

    def capitalize(self, value: str) -> str:
        return value.capitalize()

    def trim(self, value: str) -> str:
        return value.strip()


strings = StringMap()