"""A Web IDL parser (deps.lock's WPT snapshot's interfaces/*.idl; Web IDL §2 and its grammar, §A), for the tables
webapi's bindings are generated from.

    parse(text) -> [Definition]

Each definition is a dict: {"kind", "name", "partial", "attributes", ...}, where `attributes` is the definition's
extended attributes, each {"name", "value"} (value None, an identifier, a list of identifiers, or an argument list
as {"name", "arguments"}). Interfaces, interface mixins, namespaces and callback interfaces have "inherits" and
"members"; dictionaries have "inherits" and "members" (each a field with "required", "type" and "default");
enums have "values"; typedefs have "type"; callbacks have "type" (the return type) and "arguments"; `includes`
statements have "target" and "mixin".

A member is {"kind": "const" | "attribute" | "operation" | "constructor" | "iterable" | "async_iterable" |
"maplike" | "setlike" | "stringifier", ...}: attributes have "name", "type", "readonly", "static", "inherit",
"stringifier"; operations have "name" (None for a special one without a name), "type", "arguments", "static",
"special" (getter, setter, deleter or None) and "stringifier"; constants have "type" and "value".

A type is {"generic": None | "sequence" | "async_sequence" | "FrozenArray" | "ObservableArray" | "record" | "Promise", "name": str
(the base type, or "union"), "subtypes": [type], "nullable": bool, "attributes": [extended attribute]}.

An argument is {"name", "type", "optional", "variadic", "default", "attributes"}. A default or constant value is
{"kind": "number" | "string" | "boolean" | "null" | "sequence" | "dictionary" | "Infinity" | "-Infinity" | "NaN",
"value": text}.

Anything outside the grammar is an IdlError naming the line and what was expected.
"""

import re

_TOKEN = re.compile(r"""
    (?P<space>\s+|//[^\n]*|/\*.*?\*/)
  | (?P<decimal>-?(?:(?:[0-9]+\.[0-9]*|[0-9]*\.[0-9]+)(?:[Ee][+-]?[0-9]+)?|[0-9]+[Ee][+-]?[0-9]+))
  | (?P<integer>-?(?:0[Xx][0-9A-Fa-f]+|0[0-7]*|[1-9][0-9]*))
  | (?P<identifier>[_-]?[A-Za-z][0-9A-Z_a-z-]*)
  | (?P<string>"[^"]*")
  | (?P<other>\.\.\.|[^\t\n\r 0-9A-Za-z])
""", re.VERBOSE | re.DOTALL)

_ARGUMENT_NAME_KEYWORDS = {
    "async", "attribute", "callback", "const", "constructor", "deleter", "dictionary", "enum", "getter", "includes",
    "inherit", "interface", "iterable", "maplike", "mixin", "namespace", "partial", "readonly", "required", "setlike",
    "setter", "static", "stringifier", "typedef", "unrestricted",
}


class IdlError(Exception):
    pass


def tokenize(text):
    tokens = []
    at = 0
    line = 1
    while at < len(text):
        m = _TOKEN.match(text, at)
        if m is None:
            raise IdlError(f"line {line}: no token at {text[at:at + 20]!r}")
        kind = m.lastgroup
        value = m.group(kind)
        if kind != "space":
            tokens.append((kind, value, line))
        line += value.count("\n")
        at = m.end()
    tokens.append(("end", "", line))
    return tokens


class Parser:
    def __init__(self, text):
        self.tokens = tokenize(text)
        self.at = 0

    def peek(self, offset=0):
        return self.tokens[min(self.at + offset, len(self.tokens) - 1)]

    def fail(self, expected):
        kind, value, line = self.peek()
        raise IdlError(f"line {line}: expected {expected}, found {value or kind!r}")

    def take(self, value=None, kind=None):
        token = self.peek()
        if value is not None and token[1] != value:
            self.fail(repr(value))
        if kind is not None and token[0] != kind:
            self.fail(kind)
        self.at += 1
        return token[1]

    def accept(self, value):
        if self.peek()[1] == value and self.peek()[0] != "string":
            self.at += 1
            return True
        return False

    def identifier(self):
        return self.take(kind="identifier").lstrip("_")

    # Definitions --------------------------------------------------------------------------------------------------

    def definitions(self):
        out = []
        while self.peek()[0] != "end":
            attributes = self.extended_attributes()
            definition = self.definition()
            definition["attributes"] = attributes
            out.append(definition)
        return out

    def definition(self):
        if self.accept("callback"):
            if self.accept("interface"):
                d = self.interface_body("callback interface", partial=False)
                return d
            name = self.identifier()
            self.take("=")
            result = self.type()
            self.take("(")
            arguments = self.arguments()
            self.take(")")
            self.take(";")
            return {"kind": "callback", "name": name, "partial": False, "type": result, "arguments": arguments}
        partial = self.accept("partial")
        if self.accept("interface"):
            if self.accept("mixin"):
                return self.interface_body("interface mixin", partial)
            return self.interface_body("interface", partial)
        if self.accept("namespace"):
            return self.interface_body("namespace", partial)
        if self.accept("dictionary"):
            return self.dictionary(partial)
        if partial:
            self.fail("interface, namespace or dictionary after partial")
        if self.accept("enum"):
            name = self.identifier()
            self.take("{")
            values = []
            while not self.accept("}"):
                values.append(self.take(kind="string")[1:-1])
                if not self.accept(","):
                    self.take("}")
                    break
            self.take(";")
            return {"kind": "enum", "name": name, "partial": False, "values": values}
        if self.accept("typedef"):
            t = self.type_with_attributes()
            name = self.identifier()
            self.take(";")
            return {"kind": "typedef", "name": name, "partial": False, "type": t}
        if self.peek()[0] == "identifier" and self.peek(1)[1] == "includes":
            target = self.identifier()
            self.take("includes")
            mixin = self.identifier()
            self.take(";")
            return {"kind": "includes", "name": target, "partial": False, "target": target, "mixin": mixin}
        self.fail("a definition")

    def interface_body(self, kind, partial):
        name = self.identifier()
        inherits = None
        if self.accept(":"):
            inherits = self.identifier()
        self.take("{")
        members = []
        while not self.accept("}"):
            attributes = self.extended_attributes()
            member = self.member(kind)
            member["attributes"] = attributes
            members.append(member)
        self.take(";")
        return {"kind": kind, "name": name, "partial": partial, "inherits": inherits, "members": members}

    def dictionary(self, partial):
        name = self.identifier()
        inherits = None
        if self.accept(":"):
            inherits = self.identifier()
        self.take("{")
        members = []
        while not self.accept("}"):
            attributes = self.extended_attributes()
            required = self.accept("required")
            t = self.type_with_attributes()
            field = self.identifier()
            default = None
            if self.accept("="):
                default = self.default_value()
            self.take(";")
            members.append({"kind": "field", "name": field, "type": t, "required": required, "default": default,
                            "attributes": attributes})
        self.take(";")
        return {"kind": "dictionary", "name": name, "partial": partial, "inherits": inherits, "members": members}

    # Members ------------------------------------------------------------------------------------------------------

    def member(self, container):
        if self.accept("const"):
            t = self.type()
            name = self.identifier()
            self.take("=")
            value = self.const_value()
            self.take(";")
            return {"kind": "const", "name": name, "type": t, "value": value}
        if self.accept("constructor"):
            self.take("(")
            arguments = self.arguments()
            self.take(")")
            self.take(";")
            return {"kind": "constructor", "name": None, "arguments": arguments}
        if self.accept("stringifier"):
            if self.accept(";"):
                return {"kind": "stringifier", "name": None}
            if self.peek()[1] in ("attribute", "readonly"):
                member = self.attribute(static=False, inherit=False)
            else:
                member = self.operation(special=None, static=False)
            member["stringifier"] = True
            return member
        static = self.accept("static")
        if not static and self.accept("inherit"):
            return self.attribute(static=False, inherit=True)
        if self.peek()[1] in ("attribute", "readonly") and not self.is_collection():
            return self.attribute(static=static, inherit=False)
        if not static:
            if self.accept("async_iterable") or (self.peek()[1] == "async" and self.peek(1)[1] == "iterable"
                                                 and self.accept("async") and self.accept("iterable")):
                key, value = self.collection_types()
                arguments = []
                if self.accept("("):
                    arguments = self.arguments()
                    self.take(")")
                self.take(";")
                return {"kind": "async_iterable", "name": None, "key": key, "value": value, "arguments": arguments}
            for kind in ("iterable", "maplike", "setlike"):
                if self.accept(kind):
                    key, value = self.collection_types()
                    self.take(";")
                    return {"kind": kind, "name": None, "key": key, "value": value, "readonly": False}
            if self.accept("readonly"):
                for kind in ("maplike", "setlike"):
                    if self.accept(kind):
                        key, value = self.collection_types()
                        self.take(";")
                        return {"kind": kind, "name": None, "key": key, "value": value, "readonly": True}
                self.fail("maplike or setlike after readonly")
            for special in ("getter", "setter", "deleter"):
                if self.accept(special):
                    return self.operation(special=special, static=False)
        return self.operation(special=None, static=static)

    def is_collection(self):
        return self.peek()[1] == "readonly" and self.peek(1)[1] in ("maplike", "setlike")

    def collection_types(self):
        self.take("<")
        first = self.type_with_attributes()
        second = None
        if self.accept(","):
            second = self.type_with_attributes()
        self.take(">")
        if second is None:
            return None, first
        return first, second

    def attribute(self, static, inherit):
        readonly = self.accept("readonly")
        self.take("attribute")
        t = self.type_with_attributes()
        name = self.attribute_name()
        self.take(";")
        return {"kind": "attribute", "name": name, "type": t, "readonly": readonly, "static": static,
                "inherit": inherit, "stringifier": False}

    def attribute_name(self):
        token = self.peek()
        if token[0] == "identifier" and token[1] in ("async", "required"):
            self.at += 1
            return token[1]
        return self.identifier()

    def operation(self, special, static):
        t = self.type()
        name = None
        if self.peek()[0] == "identifier":
            name = self.identifier()
        elif special is None:
            self.fail("an operation's name")
        self.take("(")
        arguments = self.arguments()
        self.take(")")
        self.take(";")
        return {"kind": "operation", "name": name, "type": t, "arguments": arguments, "static": static,
                "special": special, "stringifier": False}

    def arguments(self):
        out = []
        if self.peek()[1] == ")":
            return out
        while True:
            attributes = self.extended_attributes()
            optional = self.accept("optional")
            t = self.type_with_attributes() if optional else self.type()
            if attributes and not optional:
                t["attributes"] = attributes + t["attributes"]
                attributes = []
            variadic = False if optional else self.accept("...")
            token = self.peek()
            if token[0] == "identifier" and token[1] in _ARGUMENT_NAME_KEYWORDS:
                self.at += 1
                name = token[1]
            else:
                name = self.identifier()
            default = None
            if optional and self.accept("="):
                default = self.default_value()
            out.append({"name": name, "type": t, "optional": optional, "variadic": variadic, "default": default,
                        "attributes": attributes})
            if not self.accept(","):
                return out

    # Values -------------------------------------------------------------------------------------------------------

    def const_value(self):
        token = self.peek()
        if token[1] in ("true", "false"):
            self.at += 1
            return {"kind": "boolean", "value": token[1]}
        if token[1] in ("Infinity", "NaN"):
            self.at += 1
            return {"kind": token[1], "value": token[1]}
        # The lexer reads -Infinity as one identifier, as Web IDL's own does.
        if token[1] == "-Infinity":
            self.at += 1
            return {"kind": "-Infinity", "value": "-Infinity"}
        if token[0] in ("integer", "decimal"):
            self.at += 1
            return {"kind": "number", "value": token[1]}
        self.fail("a constant value")

    def default_value(self):
        token = self.peek()
        if token[0] == "string":
            self.at += 1
            return {"kind": "string", "value": token[1][1:-1]}
        if token[1] == "null":
            self.at += 1
            return {"kind": "null", "value": "null"}
        if token[1] == "[":
            self.take("[")
            self.take("]")
            return {"kind": "sequence", "value": "[]"}
        if token[1] == "{":
            self.take("{")
            self.take("}")
            return {"kind": "dictionary", "value": "{}"}
        return self.const_value()

    # Types --------------------------------------------------------------------------------------------------------

    def type_with_attributes(self):
        attributes = self.extended_attributes()
        t = self.type()
        t["attributes"] = attributes + t["attributes"]
        return t

    def type(self):
        if self.accept("("):
            subtypes = [self.type_with_attributes()]
            while self.accept("or"):
                subtypes.append(self.type_with_attributes())
            self.take(")")
            return self.nullable({"generic": None, "name": "union", "subtypes": subtypes, "nullable": False,
                                  "attributes": []})
        for generic in ("sequence", "async_sequence", "FrozenArray", "ObservableArray", "Promise"):
            if self.peek()[1] == generic and self.peek(1)[1] == "<":
                self.at += 2
                inner = self.type_with_attributes() if generic != "Promise" else self.type()
                self.take(">")
                return self.nullable({"generic": generic, "name": generic, "subtypes": [inner], "nullable": False,
                                      "attributes": []})
        if self.peek()[1] == "record" and self.peek(1)[1] == "<":
            self.at += 2
            key = self.type()
            self.take(",")
            value = self.type_with_attributes()
            self.take(">")
            return self.nullable({"generic": "record", "name": "record", "subtypes": [key, value],
                                  "nullable": False, "attributes": []})
        return self.nullable({"generic": None, "name": self.base_type(), "subtypes": [], "nullable": False,
                              "attributes": []})

    def nullable(self, t):
        if self.accept("?"):
            t["nullable"] = True
        return t

    def base_type(self):
        if self.accept("unsigned"):
            if self.accept("short"):
                return "unsigned short"
            self.take("long")
            if self.accept("long"):
                return "unsigned long long"
            return "unsigned long"
        if self.accept("unrestricted"):
            if self.accept("float"):
                return "unrestricted float"
            self.take("double")
            return "unrestricted double"
        if self.accept("long"):
            if self.accept("long"):
                return "long long"
            return "long"
        return self.identifier()

    # Extended attributes ------------------------------------------------------------------------------------------

    def extended_attributes(self):
        out = []
        if not self.accept("["):
            return out
        while True:
            name = self.identifier()
            value = None
            if self.accept("="):
                if self.accept("("):
                    names = []
                    while not self.accept(")"):
                        names.append(self.take()[0:])
                        self.accept(",")
                    value = [n for n in names]
                elif self.peek()[0] == "identifier" and self.peek(1)[1] == "(":
                    callee = self.identifier()
                    self.take("(")
                    value = {"name": callee, "arguments": self.arguments()}
                    self.take(")")
                elif self.accept("*"):
                    value = "*"
                else:
                    value = self.take()
            elif self.accept("("):
                value = {"name": None, "arguments": self.arguments()}
                self.take(")")
            out.append({"name": name, "value": value})
            if self.accept("]"):
                return out
            self.take(",")


def parse(text):
    return Parser(text).definitions()
