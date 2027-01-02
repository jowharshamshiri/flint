"""The model that webapi's binding tables are generated from: Flint's profile of the Web IDL interfaces (profile.json),
applied to the WPT snapshot's interface definitions (idl.py parses them).

    model(definitions, profile) -> Model

The profile names the IDL files it reads and the interfaces and namespaces Flint exposes to a Window: each with the
members it keeps ("members", the constructor among them as "constructor"), or with all of them but those it leaves
out ("except"), and with members of another that Flint gives it beside ("also", by that interface's name), where browsers have them on both and
the IDL files on one. F07: APIs outside the profile are absent, so a member not kept does not exist at all. It also names
types it drops from unions ("drop"), types it reads as others ("aliases"), and dictionary fields it leaves out
("dictionaries"). The
model merges each definition's partials and the mixins its `includes` statements name, resolves typedefs, and checks
that the profile is whole: every interface it names exists and is exposed to Window, every one an interface inherits
from is in the profile too, and every member it leaves out exists. It gives the interfaces in an order in which each
comes after the one it inherits from, with their members (none of which names an interface the profile leaves out), each operation's overloads together and its length as Web
IDL defines it (§3.7.6: the fewest arguments any overload takes), and the dictionaries, enums and callbacks that
their members' types reach.

Anything the profile names that the definitions do not hold, or that breaks one of these rules, is a ModelError naming
it.
"""

import copy


class ModelError(Exception):
    pass


def _attribute(attributes, name):
    for a in attributes:
        if a["name"] == name:
            return a
    return None


def _exposed(definition):
    """The global names a definition is exposed in, from its [Exposed]; a definition without one (a mixin, a
    callback interface) is exposed where what includes it is."""
    a = _attribute(definition["attributes"], "Exposed")
    if a is None:
        return None
    if a["value"] == "*":
        return {"*"}
    if isinstance(a["value"], list):
        return set(a["value"])
    return {a["value"]}


def merge(definitions):
    """Every definition by name, its partials' members and attributes appended, and its mixins' members added (each
    member keeping the [Exposed] of the definition it came from); typedefs by name; includes statements resolved."""
    by_name = {}
    partials = []
    includes = []
    for d in definitions:
        if d["kind"] == "includes":
            includes.append(d)
        elif d["partial"]:
            partials.append(d)
        else:
            if d["name"] in by_name:
                raise ModelError(f"{d['name']} is defined twice")
            merged = copy.deepcopy(d)
            for m in merged.get("members", []):
                m.setdefault("exposed", _exposed(d))
            by_name[d["name"]] = merged
    for p in partials:
        base = by_name.get(p["name"])
        if base is None:
            # A partial of a definition in a file the profile does not read belongs to a specification outside it.
            continue
        if base["kind"] != p["kind"]:
            raise ModelError(f"partial {p['kind']} {p['name']} is a {base['kind']}")
        exposed = _exposed(p) or _exposed(base)
        for m in copy.deepcopy(p.get("members", [])):
            m["exposed"] = exposed
            base["members"].append(m)
    for inc in includes:
        target = by_name.get(inc["target"])
        mixin = by_name.get(inc["mixin"])
        # An includes statement whose interface or mixin is in a file the profile does not read belongs to a
        # specification outside it.
        if target is None or mixin is None:
            continue
        if target is None or target["kind"] != "interface":
            raise ModelError(f"{inc['target']} includes {inc['mixin']}, but {inc['target']} is no interface")
        if mixin is None or mixin["kind"] != "interface mixin":
            raise ModelError(f"{inc['target']} includes {inc['mixin']}, which is no interface mixin")
        for m in copy.deepcopy(mixin["members"]):
            if m.get("exposed") is None:
                m["exposed"] = _exposed(target)
            m["mixin"] = mixin["name"]
            target["members"].append(m)
    return by_name


def _resolve(t, by_name, profile, seen=()):
    """A type with its typedefs replaced by what they name, the profile's aliases applied, and its dropped types
    taken out of its unions (a union left with one type is that type)."""
    t = copy.deepcopy(t)
    aliases = profile.get("aliases", {})
    if t["generic"] is None and t["name"] in aliases:
        t["name"] = aliases[t["name"]]
    d = by_name.get(t["name"])
    if t["generic"] is None and d is not None and d["kind"] == "typedef":
        if t["name"] in seen:
            raise ModelError(f"typedef {t['name']} refers to itself")
        inner = _resolve(d["type"], by_name, profile, seen + (t["name"],))
        inner["nullable"] = inner["nullable"] or t["nullable"]
        inner["attributes"] = t["attributes"] + inner["attributes"]
        return inner
    t["subtypes"] = [_resolve(s, by_name, profile, seen) for s in t["subtypes"]]
    if t["name"] == "union":
        dropped = set(profile.get("drop", []))
        kept = [s for s in t["subtypes"] if not (s["generic"] is None and s["name"] in dropped)]
        if len(kept) == 1:
            single = kept[0]
            single["nullable"] = single["nullable"] or t["nullable"]
            single["attributes"] = t["attributes"] + single["attributes"]
            return single
        t["subtypes"] = kept
    return t


def _named_types(t, out):
    if t["generic"] is None and t["name"] != "union":
        out.add(t["name"])
    for s in t["subtypes"]:
        _named_types(s, out)


# Web IDL's own types (§3.2), which no definition names.
BUILTIN_TYPES = {
    "any", "undefined", "boolean", "byte", "octet", "short", "unsigned short", "long", "unsigned long", "long long",
    "unsigned long long", "float", "unrestricted float", "double", "unrestricted double", "bigint", "DOMString",
    "ByteString", "USVString", "object", "symbol", "ArrayBuffer", "SharedArrayBuffer", "DataView", "Int8Array",
    "Int16Array", "Int32Array", "Uint8Array", "Uint16Array", "Uint32Array", "Uint8ClampedArray", "BigInt64Array",
    "BigUint64Array", "Float16Array", "Float32Array", "Float64Array", "sequence", "async_sequence", "record",
    "Promise", "FrozenArray", "ObservableArray", "union",
}


def _outside(where, named, by_name, chosen, profile):
    """What is wrong with the types `where` names: one that no file the profile reads defines, an interface the
    profile leaves out, or a type it drops that is not in a union."""
    out = []
    for t in sorted(named):
        other = by_name.get(t)
        if t in profile.get("drop", []):
            out.append(f"{where} names {t}, which the profile drops, outside a union")
        elif other is None and t not in BUILTIN_TYPES:
            out.append(f"{where} names {t}, which no file the profile reads defines")
        elif other is not None and other["kind"] in ("interface", "callback interface") and t not in chosen:
            out.append(f"{where} names {t}, which the profile leaves out")
    return out


def _required(arguments):
    """How many arguments an overload requires: those before its first optional or variadic one."""
    n = 0
    for a in arguments:
        if a["optional"] or a["variadic"]:
            break
        n += 1
    return n


def model(definitions, profile):
    by_name = merge(definitions)
    chosen = profile["interfaces"]
    errors = []
    for name, entry in chosen.items():
        d = by_name.get(name)
        if d is None:
            errors.append(f"the profile names {name}, which no IDL file defines")
            continue
        if d["kind"] not in ("interface", "namespace", "callback interface"):
            errors.append(f"the profile names {name}, a {d['kind']}")
        exposed = _exposed(d)
        if d["kind"] != "callback interface" and (exposed is None or not ({"Window", "*"} & exposed)):
            errors.append(f"the profile names {name}, which is not exposed to Window")
        parent = d.get("inherits")
        if parent is not None and parent not in chosen:
            errors.append(f"{name} inherits from {parent}, which the profile leaves out")
        names = {m.get("name") or m["kind"] for m in d.get("members", [])}
        if "members" in entry and "except" in entry:
            errors.append(f"the profile gives {name} both members and except")
        for left_out in entry.get("except", []):
            if left_out not in names:
                errors.append(f"the profile leaves out {name}.{left_out}, which {name} does not have")
        for kept in entry.get("members", []):
            if kept not in names:
                errors.append(f"the profile keeps {name}.{kept}, which {name} does not have")
        for other, given in entry.get("also", {}).items():
            there = {m.get("name") for m in by_name.get(other, {}).get("members", [])}
            for member in given:
                if member not in there:
                    errors.append(f"the profile gives {name} also {other}.{member}, which {other} does not have")
                if member in names:
                    errors.append(f"the profile gives {name} also {other}.{member}, which {name} has itself")
    if errors:
        raise ModelError("\n".join(errors))

    interfaces = []
    placed = set()
    pending = sorted(chosen)
    while pending:
        progressed = False
        for name in list(pending):
            parent = by_name[name].get("inherits")
            if parent is None or parent in placed:
                interfaces.append(name)
                placed.add(name)
                pending.remove(name)
                progressed = True
        if not progressed:
            raise ModelError(f"inheritance among {pending} has a cycle")

    reached = set()
    out = []
    for name in interfaces:
        d = by_name[name]
        entry = chosen[name]
        left_out = set(entry.get("except", []))
        allowed = set(entry["members"]) if "members" in entry else None
        members = []
        operations = {}
        also = [m for other, given in entry.get("also", {}).items() for m in by_name[other]["members"] if m.get("name") in given]
        # An allow-list keeps the members it names, and the constructor only if it names "constructor".
        own = [m for m in d.get("members", []) if allowed is None or (m.get("name") or m["kind"]) in allowed]
        for m in own + also:
            if m.get("name") in left_out:
                continue
            exposed = m.get("exposed")
            if exposed is not None and not ({"Window", "*"} & exposed):
                continue
            m = copy.deepcopy(m)
            named = set()
            for key in ("type", "key", "value"):
                if isinstance(m.get(key), dict) and "generic" in m[key]:
                    m[key] = _resolve(m[key], by_name, profile)
                    _named_types(m[key], named)
            if "arguments" in m:
                # An optional argument whose type the profile drops ends the argument list (Flint's FormData takes
                # no form, which is the page worker's).
                kept = []
                for a in m["arguments"]:
                    if a["optional"] and a["type"]["generic"] is None and a["type"]["name"] in profile.get("drop", []):
                        break
                    kept.append(a)
                m["arguments"] = kept
                # An overload that needs an argument whose type the profile drops does not exist (fill without a Path2D is another).
                if m["kind"] == "operation" and any(a["type"]["generic"] is None and a["type"]["name"] in profile.get("drop", []) for a in kept):
                    continue
            for a in m.get("arguments", []):
                a["type"] = _resolve(a["type"], by_name, profile)
                _named_types(a["type"], named)
            errors.extend(_outside(f"{name}.{m.get('name') or m['kind']}", named, by_name, chosen, profile))
            reached |= named
            if m["kind"] == "operation" and m["name"] is not None:
                group = (m["name"], m["static"])
                if group in operations:
                    operations[group]["overloads"].append(m)
                    continue
                m = {"kind": "operation", "name": m["name"], "static": m["static"], "overloads": [m],
                     "attributes": m["attributes"]}
                operations[group] = m
            members.append(m)
        for m in members:
            if m["kind"] == "operation" and "overloads" in m:
                m["length"] = min(_required(o["arguments"]) for o in m["overloads"])
        constructors = [m for m in members if m["kind"] == "constructor"]
        if constructors:
            length = min(_required(c["arguments"]) for c in constructors)
        else:
            length = 0
        out.append({
            "name": name,
            "kind": d["kind"],
            "inherits": d.get("inherits"),
            "attributes": d["attributes"],
            "members": [m for m in members if m["kind"] != "constructor"],
            "constructors": constructors,
            "length": length,
        })

    if errors:
        raise ModelError("\n".join(errors))
    dictionaries, enums, callbacks = {}, {}, {}
    queue = sorted(reached)
    while queue:
        name = queue.pop()
        d = by_name.get(name)
        if d is None or name in dictionaries or name in enums or name in callbacks:
            continue
        if d["kind"] == "dictionary":
            fields = []
            left_out = set(profile.get("dictionaries", {}).get(name, {}).get("except", []))
            for f in d["members"]:
                if f["name"] in left_out:
                    continue
                f = copy.deepcopy(f)
                f["type"] = _resolve(f["type"], by_name, profile)
                more = set()
                _named_types(f["type"], more)
                errors.extend(_outside(f"dictionary {name}.{f['name']}", more, by_name, chosen, profile))
                queue.extend(sorted(more))
                fields.append(f)
            dictionaries[name] = {"name": name, "inherits": d["inherits"], "fields": fields}
            if d["inherits"]:
                queue.append(d["inherits"])
        elif d["kind"] == "enum":
            enums[name] = {"name": name, "values": d["values"]}
        elif d["kind"] == "callback":
            callbacks[name] = {"name": name, "type": _resolve(d["type"], by_name, profile),
                               "arguments": [dict(a, type=_resolve(a["type"], by_name, profile)) for a in d["arguments"]]}
    if errors:
        raise ModelError("\n".join(errors))
    return {"interfaces": out, "dictionaries": [dictionaries[k] for k in sorted(dictionaries)],
            "enums": [enums[k] for k in sorted(enums)], "callbacks": [callbacks[k] for k in sorted(callbacks)]}
