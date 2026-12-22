from enum import Enum, auto
from typing import Optional


class TokenType(Enum):
    TEXT = auto()
    IDENT = auto()
    COLON_OPEN = auto()
    COLON_CLOSE = auto()
    BRACE_OPEN = auto()
    BRACE_CLOSE = auto()
    DOLLAR_OPEN = auto()
    DOLLAR_CLOSE = auto()
    PAREN_DOLLAR_OPEN = auto()
    PAREN_DOLLAR_CLOSE = auto()
    ANGLE_OPEN = auto()
    ANGLE_CLOSE = auto()
    PIPE_OPEN = auto()
    PIPE_CLOSE = auto()
    PERCENT_OPEN = auto()
    PERCENT_CLOSE = auto()
    AT_OPEN = auto()
    AT_CLOSE = auto()
    LPAREN = auto()
    RPAREN = auto()


class Token:
    def __init__(self, type_, value=None, pos=0):
        self.type = type_
        self.value = value
        self.pos = pos

    def __repr__(self):
        if self.value is not None:
            return f'Token({self.type}, {self.value!r}, pos={self.pos})'
        return f'Token({self.type}, pos={self.pos})'


# syntax name, opening text, closing text, opening token, closing token
DELIMITERS = (
    ('braces', '{{', '}}', TokenType.BRACE_OPEN, TokenType.BRACE_CLOSE),
    ('dollars', '${', '}', TokenType.DOLLAR_OPEN, TokenType.DOLLAR_CLOSE),
    ('paren_dollars', '$(', ')', TokenType.PAREN_DOLLAR_OPEN, TokenType.PAREN_DOLLAR_CLOSE),
    ('angles', '<', '>', TokenType.ANGLE_OPEN, TokenType.ANGLE_CLOSE),
    ('pipes', '|', '|', TokenType.PIPE_OPEN, TokenType.PIPE_CLOSE),
    ('percents', '%', '%', TokenType.PERCENT_OPEN, TokenType.PERCENT_CLOSE),
    ('at_tags', '@', '@', TokenType.AT_OPEN, TokenType.AT_CLOSE),
    ('colons', ':', ':', TokenType.COLON_OPEN, TokenType.COLON_CLOSE),
)

_OPENING_CHARS = frozenset(opening[0] for _, opening, *_ in DELIMITERS)

# character -> syntaxes that let a backslash escape it (None: any syntax)
_ESCAPES = {
    ':': ('colons',),
    '<': ('angles',),
    '>': ('angles',),
    '%': ('percents',),
    '$': ('dollars', 'paren_dollars'),
    '{': ('braces', 'dollars'),
    '}': ('braces', 'dollars'),
    '|': ('pipes',),
    '@': ('at_tags',),
    '(': None,
    ')': None,
}


class Tokenizer:
    def __init__(self, text: str, syntaxes=None, call_syntax: Optional[str] = None):
        """
        syntaxes: delimiters to recognize, or None for all of them
        call_syntax: set when `text` is the argument list of a call written in
            that syntax. Quoted strings are then literals in which only the
            call's own delimiter is still a token.
        """
        self.text = text
        self.i = 0
        self.n = len(text)
        self.tokens: list[Token] = []
        self.syntaxes = None if syntaxes is None else set(syntaxes)
        self.call_syntax = call_syntax
        self._parens: dict[int, Optional[int]] = {}

    def _syntax_enabled(self, syntax: str) -> bool:
        return self.syntaxes is None or syntax in self.syntaxes

    def _is_escapable(self, ch: str) -> bool:
        if ch not in _ESCAPES:
            return False
        if self.syntaxes is None:
            return True
        syntaxes = _ESCAPES[ch]
        return bool(self.syntaxes) if syntaxes is None else not self.syntaxes.isdisjoint(syntaxes)

    def tokenize(self) -> list[Token]:
        buf: list[str] = []
        buf_start = 0
        quote = None

        def flush_text():
            if buf:
                self.tokens.append(Token(TokenType.TEXT, ''.join(buf), buf_start))
                buf.clear()

        while self.i < self.n:
            ch = self.text[self.i]
            if not buf:
                buf_start = self.i

            if ch == '\\' and self.i + 1 < self.n:
                escaped = self.text[self.i + 1]
                if self._is_escapable(escaped):
                    buf.append(escaped)
                    self.i += 2
                    continue
                if quote is not None:
                    # a string escape such as \' is decoded by the evaluator
                    buf.append(ch + escaped)
                    self.i += 2
                    continue
            elif self.call_syntax is not None and ch in '\'"':
                if quote is None:
                    quote = ch
                elif quote == ch:
                    quote = None
            elif ch in _OPENING_CHARS:
                token = self._read_token(only=self.call_syntax if quote else None)
                if token is not None:
                    flush_text()
                    self.tokens.extend(token)
                    continue

            buf.append(ch)
            self.i += 1

        flush_text()
        return self.tokens

    def _read_token(self, only: Optional[str] = None) -> Optional[list[Token]]:
        """
        Read the complete token starting here, or return None if there is none.

        Nothing is consumed or emitted until the closing delimiter is found, so
        lookalikes such as `||`, `::` and `{{}}` stay plain text.
        """
        for syntax, opening, closing, open_type, close_type in DELIMITERS:
            if not self.text.startswith(opening, self.i) or not self._syntax_enabled(syntax):
                continue
            if only is not None and syntax != only:
                continue

            start = self.i
            ident_start = start + len(opening)
            ident_end = self._ident_end(ident_start)
            if ident_end is None:
                continue

            end = ident_end
            closing_paren = None
            if self.text.startswith('(', ident_end):
                closing_paren = self._closing_paren(ident_end)
                if closing_paren is None:
                    continue
                end = closing_paren + 1
            if not self.text.startswith(closing, end):
                continue

            self.i = end + len(closing)
            # the opening token carries the source of the whole expression
            tokens = [
                Token(open_type, self.text[start:self.i], start),
                Token(TokenType.IDENT, self.text[ident_start:ident_end], ident_start),
            ]
            if closing_paren is not None:
                tokens.append(Token(TokenType.LPAREN, pos=ident_end))
                arguments = Tokenizer(
                    self.text[ident_end + 1:closing_paren], self.syntaxes, call_syntax=syntax
                ).tokenize()
                for token in arguments:
                    token.pos += ident_end + 1
                tokens.extend(arguments)
                tokens.append(Token(TokenType.RPAREN, pos=closing_paren))
            tokens.append(Token(close_type, pos=end))
            return tokens
        return None

    def _ident_end(self, start: int) -> Optional[int]:
        if start >= self.n or not self.text[start].isalnum():
            return None
        # `max-players` is a name, the `30-11` in `10:30-11:00` is not
        allowed = '._-' if self.text[start].isalpha() else '._'
        end = start + 1
        while end < self.n and (self.text[end].isalnum() or self.text[end] in allowed):
            end += 1
        return None if self.text[end - 1] in '_-' else end

    def _closing_paren(self, start: int) -> Optional[int]:
        """
        Find the `)` that closes the `(` at `start`, skipping quoted strings.

        Every parenthesis passed on the way is remembered, so text full of
        unclosed calls is not rescanned from each of them.
        """
        if start not in self._parens:
            pending: list[int] = []
            quote = None
            escaped = False
            for index in range(start, self.n):
                ch = self.text[index]
                if quote is not None:
                    if escaped:
                        escaped = False
                    elif ch == '\\':
                        escaped = True
                    elif ch == quote:
                        quote = None
                elif ch in '\'"':
                    quote = ch
                elif ch == '(':
                    pending.append(index)
                elif ch == ')':
                    self._parens[pending.pop()] = index
                    if not pending:
                        break
            for index in pending:
                self._parens[index] = None
        return self._parens[start]
