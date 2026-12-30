# flint_html

A page's HTML parser, over the can hatch: what the elements of a page and its scripts need of parsing and writing HTML, and XML
documents ([docs/interfaces.md](../../docs/interfaces.md#the-flint_html-crate)). `src/lib.rt` says what each module holds.

Its tests are T01's of parser ordering, document.write, fragments and markup that script sets, and those of limits and of XML. rack
builds, tests and verifies it ([docs/rack.md](../../docs/rack.md)).
