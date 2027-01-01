"""The API reference has every method, parameter, error, configuration member and limit that the protocol's schema has.

    docs_test.py API_REFERENCE WIRE_SCHEMA OPERATOR_GUIDE LAUNCHER

And the operator guide names each setting of the host that the launcher names when it is refused user namespaces.
"""

import json
import re
import sys

FAILURES = []
# The schema's limits by the rows that tell of them, those that the text tells of, and those of the protocol's own form.
ROWS = {
    "lineBytes": "Request line", "typeTextBytes": "`text` of `type` and of `input`", "selectorBytes": "`selector`, `name`", "attributeNameBytes": "`selector`, `name`",
    "evaluateSourceBytes": "`source`; `args`", "evaluateArgsBytes": "`source`; `args`", "evaluateResultBytes": "Value of `evaluate`",
    "queryAllNodes": "Matches of `queryAll`", "screenshotMaxWidth": "Screenshot", "screenshotMaxHeight": "Screenshot", "screenshotPngBytes": "Screenshot",
    "consoleMessageBytes": "Console message; messages kept", "consoleEntries": "Console message; messages kept", "historyEntries": "History entries",
    "redirects": "Redirects of a navigation", "urlBytes": "`url`",
    "filters": "Filters of `collect`; `methods` of one", "filterMethods": "Filters of `collect`; `methods` of one",
    "filterUrlBytes": "A filter's `url`; its `requestBody`", "filterRequestBodyBytes": "A filter's `url`; its `requestBody`", "keptBytes": "Responses that are kept",
    "keptRequestBodyBytes": "Body of a request that is kept; its address", "keptAddressBytes": "Body of a request that is kept; its address",
    "takeBytes": "Body in one answer of `take`",
}
ELSEWHERE = ("configBytes", "caBundleBytes", "allowOrigins")
UNTOLD = ("jsonDepth", "duplicateWindow", "requestIdChars", "caBundlePathBytes")


def check(condition, what):
    print(("ok   " if condition else "FAIL ") + what)
    if not condition:
        FAILURES.append(what)


def table(text, heading):
    """The rows of the first table under a heading, each a list of its cells."""
    after = text.split(f"\n{heading}\n", 1)[1].split("\n## ", 1)[0]
    rows = [line.strip().strip("|").split(" | ") for line in after.splitlines() if line.startswith("|")]
    return [[cell.strip() for cell in row] for row in rows[2:]]


def quoted(cell):
    return set(re.findall(r"`([^`]+)`", cell))


def written(value):
    """The ways that a limit is written: with commas, plain, or in KiB or MiB."""
    ways = {f"{value:,}", str(value)}
    for unit, name in [(1024 * 1024, "MiB"), (1024, "KiB")]:
        if value % unit == 0:
            ways.add(f"{value // unit} {name}")
    return ways


def main():
    api, schema, guide, launcher = (open(path, encoding="utf-8").read() for path in sys.argv[1:5])
    defs = json.loads(schema)["$defs"]
    methods = {}
    for row in table(api, "## Methods"):
        for name in quoted(row[0]):
            methods[name] = row
    request = defs["request"]
    asked = {name: None for name in request["properties"]["method"]["enum"]}
    for rule in request["allOf"]:
        method = rule["if"]["properties"]["method"]
        for name in method.get("enum", [method.get("const")]):
            asked[name] = rule["then"]["properties"]["params"]["$ref"]
    check(len(asked) >= 19 and set(methods) == set(asked), f"the methods are the schema's {len(asked)}: {sorted(set(methods) ^ set(asked))}")
    for name, reference in sorted(asked.items()):
        if reference is None or name not in methods:
            check(False, f"{name} has parameters in the schema, and a row here")
            continue
        found = defs
        for part in reference.removeprefix("#/$defs/").split("/"):
            found = found[part]
        missing = [parameter for parameter in found.get("properties", {}) if f"`{parameter}`" not in methods[name][1]]
        check(not missing, f"{name} has its parameters: {missing}")
    errors = [name for row in table(api, "## Errors") for name in quoted(row[0])]
    check(errors == defs["errorCode"]["enum"], "the errors are the schema's, in its order")
    members = {name for row in table(api, "## Configuration") for name in quoted(row[0])}
    check(members == set(defs["config"]["properties"]), "the configuration's members are the schema's")
    limits = {row[0]: row[1] for row in table(api, "## Limits") if len(row) == 3}
    for name, value in defs["limits"]["const"].items():
        if name in ELSEWHERE:
            check(any(way in api for way in written(value)), f"the limit {name} is there: {value}")
        elif name not in UNTOLD:
            cell = limits.get(ROWS.get(name), "")
            check(any(re.search(rf"(?<![\d,]){re.escape(way)}(?![\d,]\d)", cell) for way in written(value)), f"the limit {name} is in its row: {value}")
    settings = set(re.findall(r'diagnose\("SANDBOX",\s*"[^"]*?(?:"\s*")?[^"]*?((?:kernel|user)\.[a-z_]+)', launcher))
    check(len(settings) == 3 and all(f"`{setting}`" in guide for setting in settings), f"the guide has each setting that the launcher names: {sorted(settings)}")
    print(f"{len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
