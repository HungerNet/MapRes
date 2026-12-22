from .tokenizer import DELIMITERS, TokenType, Token
from .ast import TemplateNode, TextNode, IdentNode, CallNode, Node
from typing import Optional


# opening token -> (closing token, syntax name)
_CLOSINGS = {
    open_type: (close_type, syntax)
    for syntax, _, _, open_type, close_type in DELIMITERS
}


class ParserError(Exception):
    pass


class Parser:
    def __init__(self, tokens: list[Token]):
        self.tokens = tokens
        self.i = 0
        self.n = len(tokens)

    def peek(self, k: int = 0) -> Optional[Token]:
        idx = self.i + k
        return self.tokens[idx] if idx < self.n else None

    def advance(self, k: int = 1) -> None:
        self.i += k

    def expect(self, type_: TokenType) -> Token:
        tok = self.peek()
        if tok is None or tok.type != type_:
            raise ParserError(f'Expected {type_}, got {tok}')
        self.advance()
        return tok

    def parse(self) -> TemplateNode:
        return self.parse_until(())

    def parse_until(self, stop_types: tuple[TokenType, ...]) -> TemplateNode:
        children: list[Node] = []
        while True:
            tok = self.peek()
            if tok is None or tok.type in stop_types:
                break
            if tok.type is TokenType.TEXT:
                children.append(TextNode(tok.value))
                self.advance()
            else:
                children.append(self.parse_token())
        return TemplateNode(children)

    def parse_token(self) -> Node:
        opening = self.peek()
        if opening.type not in _CLOSINGS:
            raise ParserError(f'Unexpected token {opening}')
        self.advance()
        closing_type, syntax = _CLOSINGS[opening.type]
        name = self.expect(TokenType.IDENT).value

        if self.peek() and self.peek().type is TokenType.LPAREN:
            self.advance()
            arg = self.parse_until((TokenType.RPAREN,))
            self.expect(TokenType.RPAREN)
            self.expect(closing_type)
            return CallNode(name=name, arg=arg, syntax=syntax, raw=opening.value)

        self.expect(closing_type)
        return IdentNode(name=name, syntax=syntax, raw=opening.value)
