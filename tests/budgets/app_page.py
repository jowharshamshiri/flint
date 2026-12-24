"""The scripted fixture of N04 (docs/specification.md §11), the same bytes in every run: a small application that shows orders.

docs/workloads.md says why it is as it is. Its document has 5,000 nodes once it is ready, 500 KiB of JavaScript in ten files, every
function of which runs, and 20 fetches of 4 MiB together, made at once, whose every order is parsed and kept. `#app.ready` says that all are in
and shown. A click on `#sum` reads all the orders, marks the shown rows of one region and writes the answer to `#result.ready`.
"""

import json
import random

NODES = 5000
SCRIPT_BYTES = 500 * 1024
FETCHES = 20
FETCHED_BYTES = 4 * 1024 * 1024
FILES = 10
REGIONS = ["north", "east", "south", "west", "centre"]
CITIES = ["Aarhus", "Bergen", "Coimbra", "Dresden", "Eindhoven", "Firenze", "Gdansk", "Haarlem", "Innsbruck", "Jyvaskyla"]
NAMES = ["Ada Lindqvist", "Bram de Vries", "Chiara Conti", "Dario Kovac", "Elif Yilmaz", "Farid Rahimi", "Greta Holm", "Henrik Dahl"]
STATES = ["new", "paid", "packed", "sent", "delivered"]
NOTES = ["Leave the parcel with the neighbour at number 12.", "Call before delivery, the bell is broken.", "Gift: no invoice in the box, please.", ""]

STYLE = """
body { margin: 0; font: 14px sans-serif; color: #1d3557 }
header { display: flex; gap: 12px; padding: 12px; background: #1d3557; color: white }
#orders { display: block; padding: 8px }
.row { display: flex; border-bottom: 1px solid #a8dadc; padding: 2px 4px }
.row:nth-child(even) { background: #f1faee }
.row > span { flex: 1; overflow: hidden }
.row > b { width: 90px; text-align: right }
.row.chosen { background: #e9c46a; font-weight: bold }
.late { color: #e76f51 }
#result { padding: 12px } #result.ready { border: 1px solid #2a9d8f }
"""

APP = """'use strict';
const orders = [];
const $ = (selector) => document.querySelector(selector);
function element(name, text, kind) {
  const made = document.createElement(name);
  if (kind) made.className = kind;
  if (text !== undefined) made.textContent = text;
  return made;
}
function show(order) {
  const row = element('div', undefined, 'row');
  row.dataset.region = order.region;
  row.append(element('span', order.id), element('span', order.customer), element('span', order.city), element('span', order.state, order.late ? 'late' : ''), element('b', order.total.toFixed(2)));
  return row;
}
function nodes(root) {
  let count = 1;
  for (let child = root.firstChild; child; child = child.nextSibling) count += nodes(child);
  return count;
}
async function load(part) {
  const answer = await fetch('/orders/' + part + '.json');
  if (!answer.ok) throw new Error('part ' + part + ': ' + answer.status);
  return (await answer.json()).orders;
}
async function start() {
  let checked = 0;
  for (const [name, rule] of rules) checked += rule({ id: name, total: checked % 97, lines: [1, 2, 3] });
  $('#checked').textContent = String(checked);
  const parts = await Promise.all(Array.from({ length: FETCHES }, (_, part) => load(part)));
  for (const part of parts) orders.push(...part);
  // Rows, of 11 nodes each, up to the page's number of nodes, and single elements for what is left.
  const room = NODES - nodes(document), rows = Math.floor(room / 11);
  const shown = document.createDocumentFragment();
  for (const order of orders.slice(0, rows)) shown.append(show(order));
  $('#orders').append(shown);
  for (let i = rows * 11; i < room; i += 1) $('footer').append(element('i'));
  $('#app').classList.add('ready');
}
$('#sum').addEventListener('click', () => {
  const totals = new Map();
  for (const order of orders) totals.set(order.region, (totals.get(order.region) || 0) + order.total);
  const region = $('#region').value;
  let chosen = 0;
  for (const row of document.querySelectorAll('.row')) {
    const is = row.dataset.region === region;
    row.classList.toggle('chosen', is);
    if (is) { chosen += 1; row.lastElementChild.textContent = '#' + chosen; }
  }
  const result = $('#result');
  result.textContent = region + ': ' + Math.round(totals.get(region)) + ' in ' + chosen + ' rows of ' + orders.length;
  result.classList.add('ready');
});
start().catch((error) => { $('#checked').textContent = String(error); });
"""


def scripts():
    """The files, by name: nine of rules, which the application runs each of, and the application's own."""
    chance = random.Random(4)
    app = APP.replace("FETCHES", str(FETCHES)).replace("NODES", str(NODES)).encode()
    names = ["customer", "delivery", "discount", "freight", "invoice", "parcel", "payment", "refund", "stock", "tax"]
    files, number = {}, 0
    room = SCRIPT_BYTES - len(app)
    for i in range(FILES - 1):
        size = room // (FILES - 1) + (room % (FILES - 1) if i == FILES - 2 else 0)
        text = "'use strict';\n" + ("const rules = new Map();\n" if i == 0 else "")
        while True:
            name = f"{chance.choice(names)}{number}"
            low, step, weight = chance.randrange(5, 400), chance.randrange(2, 9), chance.random()
            rule = (f"rules.set('{name}', function {name}(order) {{\n  const limits = {{ low: {low}, high: {low * step}, weight: {weight:.6f} }};\n"
                    f"  let score = 0;\n  for (const [place, line] of order.lines.entries()) {{\n    const part = (line * {step} + place) % limits.high;\n"
                    f"    if (part > limits.low) score += Math.floor(part * limits.weight);\n    else score += '{name}'.length + place;\n  }}\n"
                    f"  const label = `${{order.id}}/${{score}}`;\n  return label.startsWith('{name}') ? score + (order.total > {low} ? 1 : 0) : 0;\n}});\n")
            if len(text) + len(rule) + 3 > size:
                break
            text += rule
            number += 1
        files[f"/rules{i}.js"] = (text + "//" + "-" * (size - len(text) - 3) + "\n").encode()
    files["/app.js"] = app
    assert sum(map(len, files.values())) == SCRIPT_BYTES
    return files


def orders():
    """The 20 answers, by path."""
    chance = random.Random(20)
    files, number = {}, 0
    size = FETCHED_BYTES // FETCHES
    for part in range(FETCHES):
        listed, used = [], 64
        while True:
            name = chance.choice(NAMES)
            order = {"id": f"order-{number:06}", "customer": name, "email": f"{name.split()[0].lower()}.{chance.randrange(10 ** 4):04}@mail.example",
                     "city": chance.choice(CITIES), "region": REGIONS[number % len(REGIONS)], "state": chance.choice(STATES),
                     "placed": f"2026-{chance.randrange(1, 13):02}-{chance.randrange(1, 29):02}T{chance.randrange(24):02}:{chance.randrange(60):02}:00Z",
                     "total": chance.randrange(500, 99999) / 100, "late": chance.random() < 0.1, "note": chance.choice(NOTES)}
            wrote = len(json.dumps(order)) + 2
            if used + wrote > size:
                break
            listed.append(order)
            used += wrote
            number += 1
        text = json.dumps({"part": part, "orders": listed})
        files[f"/orders/{part}.json"] = (text + " " * (size - len(text))).encode()
    assert sum(map(len, files.values())) <= FETCHED_BYTES
    return files


def files():
    """Every file of the fixture: path to (type, bytes)."""
    code = scripts()
    page = (f"<!doctype html>\n<html lang=en><head><title>Orders</title><style>{STYLE}</style></head><body><div id=app>"
            f"<header><h1>Orders</h1><select id=region>{''.join(f'<option>{r}</option>' for r in REGIONS)}</select><button id=sum>Sum</button><i id=checked></i></header>"
            f"<p id=result></p><div id=orders></div><footer></footer></div>{''.join(f'<script src={path}></script>' for path in code)}</body></html>\n").encode()
    made = {"/": ("text/html; charset=utf-8", page)}
    made.update({path: ("text/javascript; charset=utf-8", body) for path, body in code.items()})
    made.update({path: ("application/json", body) for path, body in orders().items()})
    return made
