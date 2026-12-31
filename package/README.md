# flint @RELEASE@

flint is a headless web browser engine for x86-64 Linux. An application drives it over standard input and output, one JSON object a line: it
opens pages, clicks, types, reads and takes pictures.

## Try it

```sh
./flint --self-test
python3 examples/greeting.py ./flint
```

The self-test checks that flint can isolate its pages on this host; if it cannot, the message says what is missing, and
[docs/operator-guide.md](docs/operator-guide.md) what to do. The example needs Python 3 and nothing else. It starts its own web page on
127.0.0.1:8443, fills in the form, and prints `success: Hello, Ada, in result.png of 1280 x 720`.

## On Ubuntu

Ubuntu 23.10 and later lets a program isolate its processes only if an AppArmor profile names it. An administrator does this once:

1. Put this folder where only root can write, such as `/opt/flint`. Whoever can replace the program there gets what the profile grants.
2. Write `/etc/apparmor.d/flint`:

   ```
   abi <abi/4.0>,
   include <tunables/global>

   profile flint /opt/flint/flint flags=(unconfined) {
     userns,
   }
   ```

3. Load it, and check:

   ```sh
   sudo apparmor_parser -r /etc/apparmor.d/flint
   /opt/flint/flint --self-test
   ```

## Documents

| Document | What it is for |
|---|---|
| [docs/getting-started.md](docs/getting-started.md) | A tutorial. Its first step, the install, is for flint built from its source |
| [docs/api-reference.md](docs/api-reference.md) | Every command, method, error and limit |
| [docs/operator-guide.md](docs/operator-guide.md) | Isolation, origins, certificates, limits and recovery. What it says of installing is for flint built from its source |
| [docs/supported-profile.md](docs/supported-profile.md) | What pages may use |

`schemas/` has the protocol as JSON Schema. `manifest.json` lists every file with its SHA-256, and `sbom.spdx.json` what flint is made of.

## Licence

flint is under the Apache License 2.0, in `LICENSE`. [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md), `licenses/` and `resources/fonts/` have the licences
of what comes from others. glibc and FriBidi, under the LGPL 2.1 or later, are linked into flint's native programs:
`flint-@RELEASE@-relink-linux-x86_64.tar.zst`, published beside this archive, has their sources and all that you need to link the programs with
versions of your own.
