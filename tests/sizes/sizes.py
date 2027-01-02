"""What a crate's proofs lack before they can be checked: sizes.py CRATE...

Rattle wants a size for every function of a `#![total]` crate that may come back to itself, and a line in specs/Allows.antt for every module that may do more than
allocate. This reads the sources, and says without a proof, for each folder CRATE, its library and its programs:
  - the recursive functions that have no size;
  - the sizes that no longer fit: their function is gone, or has other parameters;
  - the sizes that have to rise, since their function calls one whose size is no smaller;
  - the modules without a line in Allows.antt: where most modules of tests have one, or most of those whose functions come back through another
    crate, all need one.
It fails if there are any. It reads calls by their names, and types only where a parameter says them, so the proof has the last word.
"""
import collections
import copy
import pathlib
import re
import sys

WORD = re.compile(r"\w+")
LITERAL = re.compile(r"//[^\n]*|/\*.*?\*/|b?r(#*)\".*?\"\1|b?\"(?:\\.|[^\"\\])*\"|b?'(?:\\[^']+|\\'|[^'\\])'", re.S)
SIZE = re.compile(r"^(?!abbrev)(\S+)-size ([^=:\n]*)= (.*)$", re.M)
SUM = re.compile(r"(?:(.*\S) \+ )?(\d+)")
# In place of a call's arguments: the callee may come back to the function, by a trait that this crate implements.
BACK = "back"
CLOSING = {"(": ")", "{": "}", "[": "]"}


def closing(text, at):
    """Where the bracket at `at` closes."""
    depth = 0
    for i in range(at, len(text)):
        depth += (text[i] == text[at]) - (text[i] == CLOSING[text[at]])
        if depth == 0:
            return i
    raise ValueError("a bracket does not close")


def pieces(text):
    """`text` cut at the commas that are in no bracket."""
    out, depth = [""], 0
    for i, c in enumerate(text):
        depth += (c in "([{<") - (c in ")]}" or c == ">" and text[i - 1] not in "-=")
        if c == "," and depth == 0:
            out.append("")
        else:
            out[-1] += c
    return [p.strip() for p in out if p.strip()]


def until_closed(text):
    """`text` up to the comma or the bracket that ends the expression it begins with."""
    depth = 0
    for i, c in enumerate(text):
        if depth == 0 and c in ",;)]}":
            return text[:i]
        depth += (c in "([{") - (c in ")]}")
    return text


def head(kind):
    """The name of a type without references, lifetimes and arguments."""
    found = re.match(r"(?:&\s*)?(?:'\w+\s+)?(?:mut\s+)?(?:\w+::)*(\w+)", kind.strip())
    return found[1] if found else None


class Function:
    def __init__(self, module, owner, name, generics, parameters, body, trait, bounds):
        self.module, self.owner, self.name, self.generics, self.body, self.trait = module, owner, name, generics, body, trait
        self.bounds = set(WORD.findall(bounds))
        self.names, self.types, self.closures, self.is_closure = [], {}, [], False
        for p in parameters:
            own = re.match(r"(?:&\s*)?(?:'\w+\s+)?(?:mut\s+)?self\b", p)
            name = "self" if own else re.sub(r"^mut\s+", "", p.split(":")[0].strip())
            self.names.append(name)
            self.types[name] = owner if own else head(p.split(":", 1)[1])


class Crate:
    def __init__(self, folder):
        self.folder, self.functions, self.uses, self.modules, self.texts = folder, {}, {}, {}, {}
        # A program has its sources in its own folder.
        place, root = (folder, "main.rt") if (folder / "main.rt").exists() else (folder / "src", "lib.rt")
        self.read(place, place / root, (), False)
        self.sizes = {}
        for path in sorted((folder / "proofs").rglob("*.antt")):
            for name, arguments, value in SIZE.findall(path.read_text()):
                self.sizes[re.sub(r"-Fn\w*-call\w*$", "", name)] = (arguments.split(), value.strip())

    def read(self, place, path, module, is_test):
        text = LITERAL.sub(lambda m: " " if m[0].startswith("/") else '""', path.read_text())
        self.modules[module] = is_test
        if not module:
            self.is_total = re.search(r"^#!\[total\]", text, re.M) is not None
        for m in re.finditer(r"((?:#\[[^\n]*\]\s*)*)(?:pub(?:\([^)]*\))?\s+)?mod (\w+);", text):
            inner = place / (m[2] + ".rt")
            if not inner.exists():
                inner = place / m[2] / "mod.rt"
            self.read(place / m[2], inner, module + (m[2],), is_test or "cfg(test)" in m[1])
        if is_test:
            return
        self.uses[module], self.texts[module] = {}, text
        for m in re.finditer(r"^(?:pub )?use ([^;]+);", text, re.M):
            self.used(module, [], m[1])
        owners, seen = [], collections.Counter()
        for m in re.finditer(r"^impl\b([^{;]*)\{", text, re.M):
            seen[m[1]] += 1
            owners.append((m.end() - 1, closing(text, m.end() - 1), m[1], [str(seen[m[1]])] if seen[m[1]] > 1 else []))
        for m in re.finditer(r"((?:#\[[^\n]*\]\s*)*)(?:pub(?:\([^)]*\))?\s+)?(?:const )?fn (\w+)\s*(<[^(]*>)?\(", text):
            last = closing(text, m.end() - 1)
            begin = text.find("{", last)
            # A contract stands between the head and the body, each clause in brackets of its own.
            after = last
            while begin >= 0 and re.search(r"\b(?:requires|ensures|total_if)(?:\s+\w+)?\s*$", text[after:begin]):
                after = closing(text, begin) + 1
                begin = text.find("{", after)
            if begin < 0 or ";" in re.sub(r"\[[^\]]*\]", "", text[after:begin]) or "#[partial]" in m[1]:
                continue
            owner, number = next(((h, n) for a, b, h, n in owners if a < m.start() < b), (None, []))
            kind, trait, spelled = None, None, []
            bounds = (m[3] or "") + text[last:begin].partition(" where ")[2]
            if owner is not None:
                if owner.startswith("<"):
                    depth = 0
                    for i, c in enumerate(owner):
                        depth += (c == "<") - (c == ">")
                        if depth == 0:
                            break
                    bounds, owner = bounds + owner[:i], owner[i + 1:]
                owner, _, where = owner.partition(" where ")
                bounds += where
                trait, _, of = owner.rpartition(" for ")
                kind, trait, spelled = head(of), head(trait) if trait else None, ["impl"] + WORD.findall(owner) + number
            full = "-".join(list(module) + spelled + [m[2]])
            body = text[begin:closing(text, begin) + 1]
            f = self.functions[full] = Function(module, kind, m[2], (owner, m[3]), pieces(text[m.end():last]), body, trait, bounds)
            # The proof names a closure by its number in its function, which calls it.
            for c in re.finditer(r"[(,=]\s*(?:move\s*)?\|[^|]*\|", body):
                end = c.end() + len(body[c.end():]) - len(body[c.end():].lstrip())
                end = closing(body, end) + 1 if body[end] == "{" else end + len(until_closed(body[end:]))
                f.closures.append(f"{full}-closure-{len(f.closures) + 1}")
                self.functions[f.closures[-1]] = inner = copy.copy(f)
                inner.body, inner.trait, inner.closures, inner.is_closure = body[c.end():end], None, [], True

    def used(self, module, before, tree):
        tree = tree.strip()
        if "{" in tree:
            at = tree.index("{")
            for piece in pieces(tree[at + 1:closing(tree, at)]):
                self.used(module, before + [p for p in tree[:at].split("::") if p.strip()], piece)
            return
        path, _, other = tree.partition(" as ")
        path = before + path.strip().split("::")
        if path[-1] == "self":
            path.pop()
        self.uses[module][other.strip() or path[-1]] = path


def calls(crate, others):
    """For each function those with a size or in this crate that it calls, each with the call's arguments, None where they are not known."""
    methods, free, traits = collections.defaultdict(list), {}, collections.defaultdict(list)
    for name, f in crate.functions.items():
        if f.is_closure:
            continue
        if f.owner:
            methods[f.owner, f.name].append(name)
            traits[f.trait].append(name)
        else:
            free[f.module + (f.name,)] = name
    for package, other in others.items():
        for name, f in other.functions.items():
            if f.is_closure:
                continue
            if f.owner:
                methods[f.owner, f.name].append((package, name))
            else:
                free[(package,) + f.module + (f.name,)] = (package, name)

    def implemented(bounds, package):
        return [
            n for trait in bounds for n in traits.get(trait, [])
            if package is None or any(u[0] == package and u[-1] == trait for u in crate.uses[crate.functions[n].module].values())
        ]

    macros = {}
    for module, text in crate.texts.items():
        for m in re.finditer(r"macro_rules! (\w+)\s*\{", text):
            called = re.finditer(r"\$crate::((?:\w+::)*\w+)\(|(?<![\w.:!$])(\w+)\(", text[m.end():closing(text, m.end() - 1)])
            macros[m[1]] = [tuple(c[1].split("::")) if c[1] else module + (c[2],) for c in called]

    edges = {}
    for name, f in crate.functions.items():
        found, uses = [], crate.uses[f.module]
        # What a call by its name alone may be besides a function: a closure, or a parameter.
        local = set(re.findall(r"\blet (?:mut )?(\w+)(?:\s*:[^=;]*)?\s*=\s*(?:move\s*)?\|", f.body)) | set(f.names)
        for m in re.finditer(r"(?:(?<![\w.:])((?:\w+::)*)|\b(\w+)\s*\.\s*)(\w+)(?:::<[^()]*?>)?\(", f.body):
            arguments = pieces(f.body[m.end():closing(f.body, m.end() - 1)])
            if m[2]:
                kind = f.types.get(m[2])
                targets = methods.get((kind, m[3]), []) if f.body[m.start() - 1] != "." else []
                arguments = [m[2]] + arguments
            else:
                path = [p for p in m[1].split("::") if p]
                if path and path[0] == "Self":
                    path[0] = f.owner
                targets = []
                if len(path) >= 1 and path[-1][0].isupper():
                    targets = methods.get((uses.get(path[-1], [path[-1]])[-1], m[3]), [])
                else:
                    whole = path + [m[3]]
                    # A module may have the name of a function of this one, which is what is called.
                    whole = list(f.module) + whole if not path and f.module + (m[3],) in free else uses[whole[0]] + whole[1:] if whole[0] in uses else whole if path else list(f.module) + whole
                    whole = tuple(whole[1:] if whole[0] == "crate" else whole)
                    targets = [free[whole]] if whole in free and (path or m[3] not in local) else []
            found += [(t, arguments) for t in targets if t != name or arguments]
        # A macro of the module, whose calls are its own.
        for m in re.finditer(r"\b(\w+)!", f.body):
            found += [(free[whole], None) for whole in macros.get(m[1], []) if whole in free]
        # One that is generic over a trait comes back by what this crate implements of the trait.
        found += [(c, None) for c in f.closures]
        edges[name] = found + [(n, BACK) for t, _ in found if t in crate.functions for n in implemented(crate.functions[t].bounds, None)]
    for package, other in others.items():
        for name, f in other.functions.items():
            edges[package, name] = [(n, BACK) for n in implemented(f.bounds, package)]
    return edges


def cycles(edges):
    """The functions that may come back to themselves."""
    index, low, stack, on, out = {}, {}, [], set(), set()
    for root in edges:
        if root in index:
            continue
        index[root] = low[root] = len(index)
        stack.append(root)
        on.add(root)
        work = [(root, iter([t for t, _ in edges[root]]))]
        while work:
            at, rest = work[-1]
            for to in rest:
                if to not in index:
                    index[to] = low[to] = len(index)
                    stack.append(to)
                    on.add(to)
                    work.append((to, iter([t for t, _ in edges.get(to, [])])))
                    break
                if to in on:
                    low[at] = min(low[at], index[to])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[at])
                if low[at] == index[at]:
                    group = []
                    while not group or group[-1] != at:
                        group.append(stack.pop())
                        on.discard(group[-1])
                    if len(group) > 1 or any(t == at for t, _ in edges[at]):
                        out.update(group)
    return out


def check(folder, others):
    crate = Crate(folder)
    edges, problems = calls(crate, others), []
    recursive = {n for n in cycles(edges) if isinstance(n, str)}
    # What comes before the parameters in a size is the same for all functions with the same generics.
    before = collections.defaultdict(collections.Counter)
    for name, (arguments, _) in crate.sizes.items():
        if name in crate.functions and not crate.functions[name].is_closure:
            f = crate.functions[name]
            before[f.generics][len(arguments) - len(f.names)] += 1
    for name, (arguments, _) in crate.sizes.items():
        f = crate.functions.get(name)
        if f is None:
            if "-loop" not in name:
                problems.append(f"{name}: has a size, and is no function of the crate")
        elif not f.is_closure and len(arguments) - len(f.names) != (before[f.generics].most_common(1)[0][0] if any(f.generics) else 0):
            problems.append(f"{name}: its size has {len(arguments)} arguments, which are not those of its parameters: {', '.join(f.names)}")

    def value(name):
        """A size as what it depends on, how many it adds to that, and the parameters that it names."""
        if name in recursive and name not in crate.sizes:
            own = [w for w in crate.functions[name].names if w == "budget"]
            return ("budget * 1000" if own else ""), rank[name], own
        arguments, text = crate.sizes.get(name, ([], "?"))
        m = SUM.fullmatch(text)
        on, more = (m[1] or "", int(m[2])) if m else (text, 0)
        return on, more, [w for w in WORD.findall(on) if w in arguments]

    def is_same(name, arguments):
        """Whether the call gives the function what its caller has of all that its size depends on."""
        f = crate.functions[name]
        for word in value(name)[2]:
            place = f.names.index(word) if word in f.names else None
            if arguments is None or place is None or place >= len(arguments) or arguments[place] != word:
                return False
        return True

    def floor(name):
        """The least that the size has to add, by the functions that it calls with all it has."""
        on = value(name)[0]
        least, why = 0, None
        for to, arguments in edges[name]:
            # What another crate's functions cost is theirs to prove.
            if to == name or arguments == BACK or to not in recursive:
                continue
            theirs, add, _ = value(to)
            if theirs in (on, "") and is_same(to, arguments) and add + 1 > least:
                least, why = add + 1, to
        return least, why

    # A program that need not end may come back to where it was as often as it likes.
    lacking = sorted(n for n in recursive if n not in crate.sizes and crate.is_total)
    rank = dict.fromkeys(lacking, 0)
    for _ in range(len(lacking) + 1):
        least = {n: floor(n)[0] for n in lacking}
        if least == rank:
            break
        rank = least
    for name in lacking:
        on = value(name)[0]
        problems.append(f"{name}: is recursive and has no size; by its calls, {on + ' + ' if on else ''}{rank[name]}")
    raised = {}
    sized = sorted(n for n in recursive if n in crate.sizes)
    # One that rises may lift those that call it.
    for _ in range(len(sized) + 1):
        changed = False
        for name in sized:
            (on, more, _), (least, why) = value(name), floor(name)
            if why and least > more and on in ("", "budget * 1000"):
                crate.sizes[name] = (crate.sizes[name][0], f"{on + ' + ' if on else ''}{least}")
                raised[name] = (raised.get(name, (more,))[0], least, why)
                changed = True
        for _ in lacking:
            least = {n: floor(n)[0] for n in lacking}
            if least == rank:
                break
            rank.update(least)
        if not changed:
            break
    for name, (more, least, why) in raised.items():
        problems.append(f"{name}: its size adds {more}, and has to add {least}, since it calls {why}")

    allows = folder / "specs" / "Allows.antt"
    lines = set(re.findall(r'^  \("([^"]*)"', allows.read_text(), re.M)) if allows.exists() else None
    if lines is not None:
        through = {n for n in edges if not isinstance(n, str) and edges[n]}
        for _ in edges:
            more = {n for n in edges if isinstance(n, str) and n not in through and any(t in through for t, _ in edges[n])}
            if not more:
                break
            through |= more
        foreign = {crate.functions[n].module for n in through if isinstance(n, str)}
        listed = {m for m in crate.modules if any("::".join(m[:k]) in lines for k in range(1, len(m) + 1))}
        for kind in ({m for m, is_test in crate.modules.items() if is_test}, foreign):
            if 2 * len(kind & listed) > len(kind):
                problems += [f"{'::'.join(m)}: has no line in specs/Allows.antt" for m in sorted(kind - listed)]
    return problems


def main():
    folders = [pathlib.Path(a).resolve() for a in sys.argv[1:]]
    if not folders:
        sys.exit("usage: sizes.py CRATE...")
    failed = False
    for folder in folders:
        root = next(p for p in [folder, *folder.parents] if (p / "rack-workspace.toml").exists() or p.name == "crates")
        named = {re.search(r'^name = "(.*)"', p.read_text(), re.M)[1]: p.parent for p in root.rglob("rack.toml")}
        uses = {m[1] for p in (folder / "src").rglob("*.rt") for m in re.finditer(r"\buse (\w+)::", p.read_text())}
        others = {n: Crate(f) for n, f in named.items() if n in uses and f != folder and (f / "src" / "lib.rt").exists()}
        library = [folder] if (folder / "src" / "lib.rt").exists() else []
        for each in library + sorted(p.parent for p in folder.glob("src/bin/*/main.rt")):
            for problem in check(each, others):
                print(f"{each.name}: {problem}")
                failed = True
    sys.exit(failed)


if __name__ == "__main__":
    main()
