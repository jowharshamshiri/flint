"""The grammars that inputs are made from: HTML, CSS, JavaScript and URLs. Each makes what is mostly valid and often odd. In a rule
\\x01 stands for `<` and \\x02 for `>`, which are a rule's name's."""

from mutate import Grammar

HTML = Grammar({
    "page": ["<nodes>", "<!DOCTYPE html>\n<nodes>", "\x01head\x02<nodes>\x01/head\x02\x01body<attrs>\x02<nodes>"],
    "nodes": ["<text>", "<node>", "<node><nodes>", "<nodes><node><nodes>"],
    "node": ["<text>", "\x01<tag><attrs>\x02<nodes>\x01/<tag>\x02", "\x01<tag><attrs>\x02<nodes>", "\x01/<tag>\x02", "\x01<tag><attrs>/\x02", "\x01!--<text>--\x02",
             "\x01table\x02<nodes>\x01tr\x02<nodes>\x01td\x02<nodes>\x01/table\x02", "\x01select\x02\x01option\x02<nodes>\x01/select\x02",
             "\x01svg\x02<nodes>\x01/svg\x02", "\x01math\x02\x01mi\x02<nodes>\x01/math\x02", "\x01template\x02<nodes>\x01/template\x02",
             "\x01<raw>\x02<text>\x01/<raw>\x02", "\x01a\x02\x01b\x02\x01i\x02<nodes>\x01/a\x02<nodes>\x01/b\x02", "\x01![CDATA[<text>]]\x02", "\x01?<text>\x02", "\x01!DOCTYPE <text>\x02"],
    "tag": ["p", "div", "a", "b", "i", "table", "tr", "td", "th", "tbody", "caption", "colgroup", "col", "select", "option", "optgroup", "form", "input", "button",
            "ul", "li", "dl", "dd", "dt", "h1", "h2", "pre", "br", "hr", "img", "svg", "math", "foreignObject", "desc", "title", "mi", "annotation-xml", "template",
            "body", "html", "head", "frameset", "frame", "nobr", "marquee", "applet", "object", "ruby", "rt", "rp", "font", "center", "address", "script", "style", "x-y",
            "selectedcontent", "hgroup", "search", "main", "keygen", "image", "isindex", "listing", "base", "meta", "link", "noscript", "plaintext"],
    "raw": ["textarea", "title", "script", "style", "xmp", "iframe", "noembed", "noframes", "noscript"],
    "attrs": ["", "", " <attr>", " <attr> <attr>"],
    "attr": ["id=a", "class='x y'", "selected", "encoding=text/html", "type=hidden", "xlink:href=#", "color=red", "a", "a=\"<text>\"", "a='&amp<text>'", "=", "definitionurl=x", "style='color:red'"],
    "text": ["x", " ", "&amp;", "&notin;", "&#x80;", "&#1114112;", "&#xD800;", "&not", "&ampx", "\n", "\0", "a b c", "--!\x02", "\x01", "\x02", "]]\x02", "\u00e9", "\U0001f600", "\r\n", "\x01!--", "\x01/", "&"],
})


def html(rng):
    return HTML.make(rng, "page", rng.choice((4, 8, 12, 20))).replace(b"\x01", b"<").replace(b"\x02", b">")


CSS = Grammar({
    "sheet": ["<rule>", "<rule>\n<sheet>", "<rule>\n<rule>\n<rule>", "@import url(a) <media>;<sheet>", "@namespace svg 'http://www.w3.org/2000/svg';<sheet>"],
    "rule": ["<selectors> { <decls> }", "<selectors> { <decls>; <rule> <decls> }", "@media <media> { <sheet> }", "@supports <supports> { <sheet> }", "@layer <ident> { <sheet> }", "@layer a, b.c;",
             "@keyframes <ident> { from { <decls> } <percent> { <decls> } to { <decls> } }", "@font-face { font-family: <ident>; src: url(x) format('woff2'), local(<ident>); unicode-range: U+26, U+0-7F, U+4?? }", "<decls>", "<any>"],
    "selectors": ["<complex>", "<complex>, <selectors>"],
    "complex": ["<compound>", "<compound> <comb> <complex>"],
    "comb": ["", "\x02", "+", "~"],
    "compound": ["*", "p", "#a", ".x", "svg|g", "*|*", "[title]", "[title~='u' i]", "[lang|=en]", ":hover", ":root", ":nth-child(<anb>)", ":nth-last-of-type(<anb>)", ":nth-child(<anb> of <selectors>)", ":not(<selectors>)",
                 ":is(<selectors>)", ":where(<selectors>)", ":has(<comb> <selectors>)", "::before", "::after", ":lang(en, '*-x')", ":dir(rtl)", "p<compound>", "&", "\\31 a", ":empty", ":checked"],
    "anb": ["2n+1", "odd", "-n+3", "n", "0n+0", "2147483647n-2147483648", "-0n-1", "+n", "3", "99999999999n+1"],
    "decls": ["<decl>", "<decl>; <decls>", "<decl> !important; <decls>"],
    "decl": ["<prop>: <value>", "<prop>: <value> <value>", "--v: <any>", "<prop>: var(--v, <value>)", "<prop>: <wide>", "font: italic bold 12px/2 a, serif", "grid-template: 'a b' <length> 'c d' auto / 1fr repeat(<number>, minmax(0, 1fr))",
             "background: <image> <length> <percent> / cover no-repeat, <color>", "animation: <ident> 2s <easing> infinite alternate", "transform: <transform> <transform>", "content: counter(x, upper-roman) 'a' attr(title)",
             "border: <length> solid <color>", "transition: <prop> 1s <easing> -1s", "box-shadow: inset <length> <length> <length> <color>, 0 0 red", "clip-path: polygon(<length> <percent>, 0 0)"],
    "prop": ["width", "height", "margin", "margin-left", "padding", "color", "background", "background-position", "border-radius", "border-image", "font-size", "font-family", "line-height", "display", "position", "inset", "flex", "grid-area", "grid-template-columns",
             "opacity", "z-index", "transform", "transform-origin", "translate", "rotate", "scale", "filter", "content", "counter-reset", "quotes", "white-space", "text-decoration", "text-indent", "letter-spacing", "vertical-align", "overflow", "outline", "gap", "aspect-ratio",
             "animation", "transition", "mask", "all", "src", "width\\9", "font-variation-settings", "font-feature-settings", "place-content", "columns", "will-change", "color-scheme", "tab-size", "object-position"],
    "wide": ["inherit", "initial", "unset", "revert", "revert-layer"],
    "value": ["<length>", "<percent>", "<color>", "<number>", "<ident>", "<calc>", "<image>", "'<text>'", "<easing>", "<transform>", "auto", "none", "attr(title px, 1px)", "<value> <value>", "<value>, <value>", "<value> / <value>"],
    "length": ["0", "1px", "-1em", "<number>px", "<number>rem", "<number>vw", "1e3cm", ".5in", "<number>ch", "<calc>"],
    "percent": ["50%", "<number>%", "-0%", "calc(<number> * 1%)"],
    "number": ["0", "1", "-1", "2.5", "1e10", "-1e-10", "1e308", "1e400", "99999999999999999999", "0.0000000001", "2147483648", "+.5"],
    "calc": ["calc(1px + 2%)", "calc(<sum>)", "min(<sum>, <sum>)", "clamp(<sum>, <sum>, none)", "round(up, <sum>, <sum>)", "mod(<sum>, <sum>)", "atan2(<sum>, <sum>)", "pow(<number>, <number>)", "sqrt(<number>)", "hypot(<sum>)", "abs(<sum>)", "sign(<sum>)", "calc(infinity * 1px)", "calc(NaN * 1px)", "calc(pi)"],
    "sum": ["1px", "<length>", "<percent>", "<number>", "<sum> + <sum>", "<sum> - <sum>", "<sum> * <number>", "<sum> / <number>", "(<sum>)", "<calc>"],
    "color": ["red", "#abc", "#12345678", "#<hex>", "#<hex><hex>", "rgb(1 2 3 / 50%)", "rgba(<number>, <number>, <number>, <number>)", "hsl(<number>deg 10% 20%)", "hwb(none 1% 2%)", "lab(50% <number> <number>)", "oklch(<number> <number> <number> / none)", "color(display-p3 <number> 0 1)", "color-mix(in oklch longer hue, <color> <percent>, <color>)", "rgb(from <color> r g calc(b * 2))", "currentColor", "transparent", "light-dark(<color>, <color>)"],
    "hex": ["1", "0a", "f0F", "9bcd", "12345", "abcdef", "g"],
    "image": ["url(x)", "linear-gradient(45deg, <color>, <color> <percent>, <percent>, <color>)", "radial-gradient(circle closest-side at <percent> 0, <color>, <color>)", "conic-gradient(from <number>turn, <color> 0 <percent>, <color>)", "repeating-linear-gradient(to left top, <color> 0, <color> <length>)", "cross-fade(<image> <percent>, <image>)", "image-set(<image> 1x, 'a' 2dppx)"],
    "easing": ["ease", "linear(0, <number> <percent>, 1)", "cubic-bezier(<number>, <number>, 1, <number>)", "steps(<number>, jump-both)"],
    "transform": ["none", "translate(<length>, <percent>)", "rotate(<number>deg)", "scale(<number>)", "skew(<number>rad, 1grad)", "matrix(<number>, <number>, <number>, <number>, <number>, <number>)"],
    "media": ["screen", "not print", "(width \x02= <length>)", "(<length> \x01 width \x01= <length>)", "(min-width: <length>) and (max-aspect-ratio: 16/<number>)", "screen, (<ident>: <number>)", "not ((color) or (hover: none))", "(prefers-color-scheme: dark)"],
    "supports": ["(<decl>)", "not (<decl>)", "(<decl>) and (<decl>)", "selector(<complex>)", "((<supports>) or <supports>)", "font-tech(color-COLRv1)", "<any>"],
    "ident": ["a", "\\0", "\\110000 x", "-\\2d", "--x", "\u00e9", "None", "serif"],
    "text": ["x", "\\\n", "\\22 ", "\\", "/*"],
    "any": ["x", "{<any>}", "(<any>)", "[<any>]", "}", ";", "\x01!--", "--\x02", "/*<any>*/", "'<text>", "url(<any>", "@<ident>", "#<ident>", "<number><ident>", "U+0-10FFFF", "\0", "<any> <any>", "!"],
})


def css(rng):
    return CSS.make(rng, "sheet", rng.choice((5, 8, 12, 18))).replace(b"\x01", b"<").replace(b"\x02", b">")


JS = Grammar({
    "program": ["<stat>", "<stat>\n<program>", "<stat>\n<stat>\n<stat>\n<program>"],
    "stat": ["<expr>;", "var <id> = <expr>;", "let <new> = <expr>;", "if (<expr>) { <stat> } else <expr>;", "for (var i = 0; i \x01 <small>; i++) { <stat> }", "for (var <id> of <expr>) { <stat> <flow> }", "for (var <id> in <expr>) <expr>;",
             "try { <stat> } catch (e) { <stat> } finally { <stat> }", "function <id>(<params>) { <stat> return <expr>; }", "class C <heritage>{ <member> <member> }", "switch (<expr>) { case <expr>: <stat> break; default: <stat> }", "throw <expr>;",
             "<id>.<name> = <expr>;", "<id>[<expr>] = <expr>;", "delete <id>[<expr>];", "[<id>, ...<id>] = <expr>;", "({ <name>: <id>, ...<id> } = <expr>);", "label: { <stat> break label; }", "Object.defineProperty(<id>, <key>, { get() { <stat> return <expr>; }, configurable: true });",
             "Object.setPrototypeOf(<id>, <expr>);", "<id>.length = <number>;", "with (<expr>) { <stat> }", "$262.gc();", "Promise.resolve(<expr>).then(<fn>);", "(async () =\x02 { <stat> await <expr>; <stat> })();"],
    "flow": ["", "break;", "continue;"],
    "id": ["a", "b", "c", "f", "o", "e"],
    "new": ["x", "y", "z"],
    "small": ["3", "10", "100"],
    "params": ["", "a", "a, b = <expr>", "...a", "{ a, b: [c] }"],
    "heritage": ["", "extends f ", "extends Array ", "extends null ", "extends (<expr>) "],
    "member": ["", "constructor(<params>) { super(...arguments); <stat> }", "#p = <expr>;", "static <name> = <expr>;", "get <name>() { return this.#p; }", "*[Symbol.iterator]() { yield <expr>; }", "<name>(<params>) { return super.<name>; }", "static { <stat> }"],
    "key": ["'x'", "0", "'length'", "Symbol.iterator", "'__proto__'", "'constructor'", "Symbol.toPrimitive", "Symbol.species", "<expr>"],
    "name": ["x", "length", "constructor", "__proto__", "valueOf", "toString", "next", "then", "prototype", "lastIndex", "a"],
    "number": ["0", "1", "-1", "2 ** 32", "4294967295", "2 ** 53", "NaN", "-0", "1e308", "0.5", "1000"],
    "fn": ["f", "function (<params>) { <stat> return <expr>; }", "(<params>) =\x02 <expr>", "function* () { yield <expr>; yield* <expr>; }", "async function* () { yield <expr>; }", "f.bind(<expr>, <expr>)", "new Proxy(<fn>, { apply() { <stat> return <expr>; } })"],
    "expr": ["a", "<id>", "<number>", "'\\ud800x'", "'x\\ud83d'", "'\\udc00'", "'\\u{1f600}a'", "`a${<expr>}b`", "[<expr>, <expr>, , ...<expr>]", "({ <name>: <expr>, get <name>() { <stat> return <expr>; }, [<key>]: <expr> })", "<expr> <op> <expr>", "<expr>?.<name>", "<expr>.<name>", "<expr>[<key>]", "<expr>(<expr>)",
             "new <ctor>(<expr>)", "(<fn>)", "<call>", "<call>", "typeof <expr>", "-<expr>", "~<expr>", "<id>++", "<id> \x01\x01= <expr>", "<id> ??= <expr>", "(<expr>, <expr>)", "<expr> ? <expr> : <expr>", "/<regexp>/<flags>", "<small>n", "this", "new.target", "(function () { return <expr>; })()",
             "eval(<source>)", "Function(<source>)", "Reflect.construct(<fn>, <expr>, <ctor>)", "new Proxy(<expr>, { get(t, k) { <stat> return t[k]; }, ownKeys() { return <expr>; } })"],
    "op": ["+", "-", "*", "/", "%", "**", "==", "===", "\x01", "\x02=", "&", "|", "^", "\x02\x02", "\x02\x02\x02", "\x01\x01", "&&", "||", "??", "in", "instanceof"],
    "ctor": ["Array", "Object", "Map", "Set", "WeakMap", "Proxy", "Uint8Array", "Float64Array", "BigInt64Array", "ArrayBuffer", "DataView", "RegExp", "Date", "Promise", "Error", "String", "Function", "C", "f", "Uint8ClampedArray", "WeakRef", "FinalizationRegistry"],
    "call": ["[<expr>, <expr>].<arrayop>(<fn>)", "<id>.<arrayop>(<expr>, <expr>)", "Array.from(<expr>, <fn>)", "Array(<number>).<arrayop>(<expr>, <expr>, <expr>)", "String(<expr>).<strop>(<expr>, <expr>)", "'aXbX'.<strop>(/<regexp>/<flags>, <fn>)", "JSON.stringify(<expr>, <expr>, <number>)", "JSON.parse(<source>, <fn>)", "Object.<objop>(<expr>, <expr>)",
             "/<regexp>/<flags>.exec(<expr>)", "/<regexp>/<flags>.exec('x\\ud83d')", "'a\\ud83d'.<strop>(/<regexp>/u, 'b')", "new Uint8Array(new ArrayBuffer(<small>, { maxByteLength: 1000 }), <number>)", "<id>.buffer.resize(<number>)", "$262.detachArrayBuffer(<id>.buffer)", "new DataView(new ArrayBuffer(<small>)).<viewop>(<number>, <expr>, true)", "Math.<mathop>(<expr>, <expr>)", "BigInt.asUintN(<number>, <small>n)", "new Map([[<expr>, <expr>]]).forEach(<fn>)",
             "Object.groupBy(<expr>, <fn>)", "Symbol(<expr>)", "new Date(<number>, <expr>).toISOString()", "(<number>).toString(<small>)", "(<number>).toFixed(<small>)", "(<number>).toPrecision(<small>)", "parseFloat(<expr>)", "structuredClone(<expr>)", "Atomics.add(<id>, <number>, <expr>)", "new Set(<expr>).union(new Set(<expr>))", "Iterator.from(<expr>).flatMap(<fn>).take(<number>).toArray()"],
    "arrayop": ["map", "sort", "splice", "slice", "concat", "copyWithin", "fill", "flat", "flatMap", "reduce", "reduceRight", "indexOf", "lastIndexOf", "includes", "toSorted", "toSpliced", "with", "push", "unshift", "shift", "pop", "reverse", "join", "at", "findLast", "set", "subarray", "entries"],
    "strop": ["replace", "replaceAll", "split", "match", "matchAll", "search", "padStart", "repeat", "normalize", "slice", "substring", "at", "localeCompare", "toUpperCase", "toLowerCase", "trim", "isWellFormed", "indexOf", "lastIndexOf", "codePointAt"],
    "objop": ["assign", "defineProperties", "freeze", "seal", "create", "fromEntries", "getOwnPropertyDescriptors", "entries", "getOwnPropertyNames", "is", "preventExtensions"],
    "viewop": ["getInt8", "setInt16", "getFloat64", "setFloat32", "getBigInt64", "setUint32", "setFloat16"],
    "mathop": ["max", "hypot", "pow", "atan2", "imul", "fround", "sign", "clz32", "log1p", "sumPrecise"],
    "regexp": ["a", "<atom>", "<atom><quant>", "<regexp>|<regexp>", "<atom><regexp>", "^<regexp>$"],
    "atom": ["a", ".", "(<regexp>)", "(?:<regexp>)", "(?\x01n\x02<regexp>)", "\\k\x01n\x02", "\\1", "\\2", "[^a-z\\d]", "[\\w--[a]]", "(?=<regexp>)", "(?!<regexp>)", "(?\x01=<regexp>)", "(?\x01!<regexp>)", "\\b", "\\p{Lu}", "\\u{1f600}", "[\\ud800-\\udfff]", "(?i:<regexp>)", "\\cA", "X"],
    "quant": ["*", "+", "?", "*?", "{2}", "{0,3}", "{2,}?", "{4294967295}"],
    "flags": ["", "g", "y", "gi", "u", "v", "gs", "dm", "iu"],
    "source": ["'1'", "'[1,{\"a\":2}]'", "'<name>'", "'var a = 1; a'", "'\"\\\\u0000\"'", "'function f(){}'", "'(('", "'let x; { function x(){} }'"],
})

JS_HEAD = b"var a = [1, 2.5, , 'x'], b = { x: 1 }, c = new Uint8Array(16), o = Object.create(a), e = 0;\nfunction f(x) { return x; }\n"


def js(rng):
    return JS_HEAD + JS.make(rng, "program", rng.choice((5, 8, 12, 16))).replace(b"\x01", b"<").replace(b"\x02", b">")


URL = Grammar({
    "url": ["<scheme>:<rest>", "<rest>", "<scheme>://<auth><host><port><path><query><hash>"],
    "scheme": ["https", "http", "file", "ws", "ftp", "data", "blob", "about", "javascript", "non-special", "HTTPS", "h\tttp", "a+b-c."],
    "auth": ["", "", "u@", "u:p@", ":@", "a%40b:c@d@", "\u00e9:%zz@"],
    "host": ["example.com", "a", "1", "0x7f.1", "127.1", "256.256.256.256", "4294967295", "4294967296", "0x", "09.1", "1.2.3.4.5", "1.2.3.4.", "[::1]", "[1:2:3:4:5:6:7:8]", "[::ffff:1.2.3.4]", "[1::2::3]", "[::1.2.3]", "[fe80::1%25en0]", "[", "xn--a", "xn--ls8h", "xn--", "\u00df.de", "\u2100.com", "a\u00adb", "%41", "%zz", "a..b", "\uff10x7f.1", "\u0628a", "a\u200db", "", "a_b", "C|", "<host>.<host>"],
    "port": ["", "", ":80", ":443", ":0", ":65535", ":65536", ":", ":8a", ":00000000080"],
    "path": ["", "/", "/a/b/../c", "/./%2e/%2E%2e/", "//a", "/C|/x", "/C:/..", "\\a\\b", "/\u00e9 \"<>`{}", "/a/..//", "/%", "/..", "<path><path>"],
    "query": ["", "?", "?a=b&c", "?'\"\u00e9", "??", "?#"],
    "hash": ["", "#", "#a b`", "##", "#\0"],
    "rest": ["<path>", "//<host><path>", "///<path>", "<path><query><hash>", "/<path>", "\\\\<host>", "opaque <query><hash>", " <host> ", "\t\n<path>"],
})


def url(rng):
    return URL.make(rng, "url", 6)
