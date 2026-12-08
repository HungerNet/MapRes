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
    HASH_OPEN = auto()
    HASH_CLOSE = auto()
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


class Tokenizer:
    def __init__(self, text: str, syntaxes=None):
        self.text = text
        self.i = 0
        self.n = len(text)
        self.tokens: list[Token] = []
        self.syntaxes = None if syntaxes is None else set(syntaxes)

    def _syntax_enabled(self, syntax: str) -> bool:
        return self.syntaxes is None or syntax in self.syntaxes

    def peek(self, k: int = 0) -> str:
        idx = self.i + k
        if idx >= self.n:
            return ''
        return self.text[idx]

    def advance(self, k: int = 1) -> None:
        self.i += k

    def match(self, s: str) -> bool:
        return self.text.startswith(s, self.i)

    def emit(self, type_, value=None) -> None:
        self.tokens.append(Token(type_, value, self.i))

    def _finish_nested_call(self, token_start, open_type, close_type, closing, start):
        if token_start >= len(self.tokens) or self.tokens[token_start].type is not TokenType.IDENT:
            return False
        if not self.match(closing):
            del self.tokens[token_start:]
            return False

        self.tokens.insert(token_start, Token(open_type, pos=start))
        self.advance(len(closing))
        self.emit(close_type)
        return True

    def tokenize(self) -> list[Token]:
        buf: list[str] = []

        def flush_text():
            if buf:
                self.emit(TokenType.TEXT, ''.join(buf))
                buf.clear()

        while self.i < self.n:
            ch = self.peek()

            # escapes
            if self._syntax_enabled('colons') and self.match(r'\:'):
                buf.append(':'); self.advance(2); continue
            if self._syntax_enabled('angles') and self.match(r'\<'):
                buf.append('<'); self.advance(2); continue
            if self._syntax_enabled('angles') and self.match(r'\>'):
                buf.append('>'); self.advance(2); continue
            if self._syntax_enabled('percents') and self.match(r'\%'):
                buf.append('%'); self.advance(2); continue
            if self._syntax_enabled('dollars') and self.match(r'\$'):
                buf.append('$'); self.advance(2); continue
            if self._syntax_enabled('braces') and self.match(r'\{'):
                buf.append('{'); self.advance(2); continue
            if self._syntax_enabled('braces') and self.match(r'\}'):
                buf.append('}'); self.advance(2); continue
            if self._syntax_enabled('pipes') and self.match(r'\|'):
                buf.append('|'); self.advance(2); continue
            if self._syntax_enabled('at_tags') and self.match(r'\@'):
                buf.append('@'); self.advance(2); continue
            if self._syntax_enabled('hash_tags') and self.match(r'\#'):
                buf.append('#'); self.advance(2); continue
            if (self.syntaxes is None or self.syntaxes) and self.match(r'\('):
                buf.append('('); self.advance(2); continue
            if (self.syntaxes is None or self.syntaxes) and self.match(r'\)'):
                buf.append(')'); self.advance(2); continue

            # --- {{IDENT}} ---
            if self._syntax_enabled('braces') and self.match('{{'):
                flush_text()
                start = self.i
                self.advance(2)
                token_start = len(self.tokens)
                ident = self._read_ident()
                # ident == None means _read_ident already emitted IDENT and nested tokens
                if ident is None:
                    if self._finish_nested_call(
                        token_start, TokenType.BRACE_OPEN, TokenType.BRACE_CLOSE, '}}', start
                    ):
                        continue
                    # nested call already emitted; expect closing '}}'
                    if self.match('}}'):
                        self.advance(2)
                        self.emit(TokenType.BRACE_CLOSE)
                        continue
                    # fallback to literal
                    self.i = start
                    buf.append(self.peek())
                    self.advance()
                    continue
                if ident is not None and self.match('}}'):
                    self.emit(TokenType.BRACE_OPEN)
                    self.emit(TokenType.IDENT, ident)
                    self.advance(2)
                    self.emit(TokenType.BRACE_CLOSE)
                    continue
                self.i = start
                buf.append(self.peek())
                self.advance()
                continue

            # --- ${IDENT} ---
            if self._syntax_enabled('dollars') and self.match('${'):
                flush_text()
                start = self.i
                self.advance(2)
                token_start = len(self.tokens)
                ident = self._read_ident()
                if ident is None:
                    if self._finish_nested_call(
                        token_start, TokenType.DOLLAR_OPEN, TokenType.DOLLAR_CLOSE, '}', start
                    ):
                        continue
                    # nested call already emitted; expect closing '}'
                    if self.peek() == '}':
                        self.advance()
                        self.emit(TokenType.DOLLAR_CLOSE)
                        continue
                    self.i = start
                    buf.append(self.peek())
                    self.advance()
                    continue
                if ident is not None and self.peek() == '}':
                    self.emit(TokenType.DOLLAR_OPEN)
                    self.emit(TokenType.IDENT, ident)
                    self.advance()
                    self.emit(TokenType.DOLLAR_CLOSE)
                    continue
                self.i = start
                buf.append(self.peek())
                self.advance()
                continue

            # --- $(IDENT) ---
            if self._syntax_enabled('paren_dollars') and self.match('$('):
                flush_text()
                start = self.i
                self.advance(2)
                token_start = len(self.tokens)
                ident = self._read_ident()
                if ident is None:
                    if self._finish_nested_call(
                        token_start,
                        TokenType.PAREN_DOLLAR_OPEN,
                        TokenType.PAREN_DOLLAR_CLOSE,
                        ')',
                        start,
                    ):
                        continue
                    self.i = start
                    buf.append(self.peek())
                    self.advance()
                    continue
                if ident is not None and self.peek() == ')':
                    self.emit(TokenType.PAREN_DOLLAR_OPEN)
                    self.emit(TokenType.IDENT, ident)
                    self.advance()
                    self.emit(TokenType.PAREN_DOLLAR_CLOSE)
                    continue
                self.i = start
                buf.append(self.peek())
                self.advance()
                continue

            # --- <IDENT> ---
            if self._syntax_enabled('angles') and ch == '<':
                flush_text()
                start = self.i
                self.advance()
                token_start = len(self.tokens)
                ident = self._read_ident()
                if ident is None:
                    if self._finish_nested_call(
                        token_start, TokenType.ANGLE_OPEN, TokenType.ANGLE_CLOSE, '>', start
                    ):
                        continue
                    # nested call already emitted; expect closing '>'
                    if self.peek() == '>':
                        self.advance()
                        self.emit(TokenType.ANGLE_CLOSE)
                        continue
                    self.i = start
                    buf.append(self.peek())
                    self.advance()
                    continue
                if ident is not None and self.peek() == '>':
                    self.emit(TokenType.ANGLE_OPEN)
                    self.emit(TokenType.IDENT, ident)
                    self.advance()
                    self.emit(TokenType.ANGLE_CLOSE)
                    continue
                self.i = start
                buf.append(self.peek())
                self.advance()
                continue

            # --- |IDENT| ---
            if self._syntax_enabled('pipes') and ch == '|':
                flush_text()
                start = self.i
                self.advance()
                token_start = len(self.tokens)
                ident = self._read_ident()
                if ident is None:
                    if self._finish_nested_call(
                        token_start, TokenType.PIPE_OPEN, TokenType.PIPE_CLOSE, '|', start
                    ):
                        continue
                    # nested call already emitted; expect closing '|'
                    if self.peek() == '|':
                        self.advance()
                        self.emit(TokenType.PIPE_CLOSE)
                        continue
                    self.i = start
                    buf.append(self.peek())
                    self.advance()
                    continue
                if ident is not None and self.peek() == '|':
                    self.emit(TokenType.PIPE_OPEN)
                    self.emit(TokenType.IDENT, ident)
                    self.advance()
                    self.emit(TokenType.PIPE_CLOSE)
                    continue
                self.i = start
                buf.append(self.peek())
                self.advance()
                continue

            # --- %IDENT% ---
            if self._syntax_enabled('percents') and ch == '%':
                flush_text()
                start = self.i
                self.advance()
                token_start = len(self.tokens)
                ident = self._read_ident()
                if ident is None:
                    if self._finish_nested_call(
                        token_start, TokenType.PERCENT_OPEN, TokenType.PERCENT_CLOSE, '%', start
                    ):
                        continue
                    # nested call already emitted; expect closing '%'
                    if self.peek() == '%':
                        self.advance()
                        self.emit(TokenType.PERCENT_CLOSE)
                        continue
                    self.i = start
                    buf.append(self.peek())
                    self.advance()
                    continue
                if ident is not None and self.peek() == '%':
                    self.emit(TokenType.PERCENT_OPEN)
                    self.emit(TokenType.IDENT, ident)
                    self.advance()
                    self.emit(TokenType.PERCENT_CLOSE)
                    continue
                self.i = start
                buf.append(self.peek())
                self.advance()
                continue

            # --- @IDENT@ ---
            if self._syntax_enabled('at_tags') and ch == '@':
                flush_text()
                start = self.i
                self.advance()
                token_start = len(self.tokens)
                ident = self._read_ident()
                if ident is None:
                    if self._finish_nested_call(
                        token_start, TokenType.AT_OPEN, TokenType.AT_CLOSE, '@', start
                    ):
                        continue
                    if self.peek() == '@':
                        self.advance()
                        self.emit(TokenType.AT_CLOSE)
                        continue
                    self.i = start
                    buf.append(self.peek())
                    self.advance()
                    continue
                if ident is not None and self.peek() == '@':
                    self.emit(TokenType.AT_OPEN)
                    self.emit(TokenType.IDENT, ident)
                    self.advance()
                    self.emit(TokenType.AT_CLOSE)
                    continue
                self.i = start
                buf.append(self.peek())
                self.advance()
                continue

            # --- #IDENT# ---
            if self._syntax_enabled('hash_tags') and ch == '#':
                flush_text()
                start = self.i
                self.advance()
                token_start = len(self.tokens)
                ident = self._read_ident()
                if ident is None:
                    if self._finish_nested_call(
                        token_start, TokenType.HASH_OPEN, TokenType.HASH_CLOSE, '#', start
                    ):
                        continue
                    if self.peek() == '#':
                        self.advance()
                        self.emit(TokenType.HASH_CLOSE)
                        continue
                    self.i = start
                    buf.append(self.peek())
                    self.advance()
                    continue
                if ident is not None and self.peek() == '#':
                    self.emit(TokenType.HASH_OPEN)
                    self.emit(TokenType.IDENT, ident)
                    self.advance()
                    self.emit(TokenType.HASH_CLOSE)
                    continue
                self.i = start
                buf.append(self.peek())
                self.advance()
                continue

            # --- :IDENT: ---
            if self._syntax_enabled('colons') and ch == ':':
                flush_text()
                start = self.i
                self.advance()
                token_start = len(self.tokens)
                ident = self._read_ident()
                if ident is None:
                    if self._finish_nested_call(
                        token_start, TokenType.COLON_OPEN, TokenType.COLON_CLOSE, ':', start
                    ):
                        continue
                    # nested call already emitted; expect closing ':'
                    if self.peek() == ':':
                        self.advance()
                        self.emit(TokenType.COLON_CLOSE)
                        continue
                    self.i = start
                    buf.append(self.peek())
                    self.advance()
                    continue
                if ident is not None and self.peek() == ':':
                    self.emit(TokenType.COLON_OPEN)
                    self.emit(TokenType.IDENT, ident)
                    self.advance()
                    self.emit(TokenType.COLON_CLOSE)
                    continue
                self.i = start
                buf.append(self.peek())
                self.advance()
                continue

            # fallback TEXT
            buf.append(ch)
            self.advance()

        flush_text()
        return self.tokens

    def _read_ident(self) -> Optional[str]:
        start = self.i
        ch = self.peek()
        if not ch or not ch.isalnum():
            return None

        self.advance()
        while True:
            nxt = self.peek()
            if not nxt:
                break
            if nxt.isalnum() or nxt in '._':
                self.advance()
            else:
                break

        ident = self.text[start:self.i]
        if ident.startswith('_') or ident.endswith('_') or '-' in ident:
            return None

        # unified nested-call support: if '(' immediately follows the ident,
        # emit IDENT + LPAREN + nested TEXT + RPAREN and return None.
        if self.peek() == '(':
            # emit IDENT token
            self.emit(TokenType.IDENT, ident)

            # consume '(' and emit LPAREN
            self.advance()
            self.emit(TokenType.LPAREN)

            # Capture arguments without treating a quoted ')' as the call end.
            nested_start = self.i
            quote = None
            escaped = False
            while self.peek():
                ch = self.peek()
                if quote is not None:
                    if escaped:
                        escaped = False
                    elif ch == '\\':
                        escaped = True
                    elif ch == quote:
                        quote = None
                elif ch in ('\'', '"'):
                    quote = ch
                elif ch == ')':
                    break
                self.advance()
            nested_text = self.text[nested_start:self.i]
            if nested_text:
                self.emit(TokenType.TEXT, nested_text)

            # consume ')' and emit RPAREN if present
            if self.peek() == ')':
                self.advance()
                self.emit(TokenType.RPAREN)

            # signal to caller that tokens were emitted already
            return None

        # no nested call; return the identifier string
        return ident
