# Operator guide

How to install flint, decide what it may reach, and keep it running. [api-reference.md](api-reference.md) has the protocol.

> flint is built with Rattle, which its authors describe as a research release that has not been audited. Use flint with sites that you control
> or are authorized to use, not for browsing the open web.

## What the host needs

- An x86-64 processor with AVX2. Intel's have it since 2013 and AMD's since 2015, but for some low-cost models.
- Linux 6.8 or later, with user namespaces and seccomp for ordinary users. No root, display, browser, language runtime or package manager.
- 512 MiB of memory for each session.
- A hard limit of the stack (`ulimit -H -s`) of 16 MiB or more, or none, which is Linux's default. The soft limit may be lower: flint sets its
  own.
- A hard limit of core dumps (`ulimit -H -c`) of 1 byte or more, or none, which is Linux's default. flint sets it to 1, so that no page's
  memory is ever written out. A hard limit of 0 does as well where `kernel.core_pattern` names a file. Where it names a program, as Ubuntu's
  does, that program would get a dump in spite of 0, and flint does not start. `sudo` sets 0 for all that it starts: add
  `Defaults rlimit_core=default` to sudoers, or start flint from the user's own login. A systemd service has `LimitCORE=`, and a container
  its `ulimit` for `core`.

## Check the archive

Get the maintainer's public key by another way than the archive. Then, with the archive, its `.sha256` and its `.sig` in one folder:

```sh
sha256sum --check flint-1.0.0-linux-x86_64.tar.zst.sha256
openssl pkeyutl -verify -pubin -inkey flint-release.pem -rawin \
  -in flint-1.0.0-linux-x86_64.tar.zst.sha256 -sigfile flint-1.0.0-linux-x86_64.tar.zst.sig
```

Both have to succeed. Do not unpack an archive that fails either.

## Install

```sh
tar --zstd -xf flint-1.0.0-linux-x86_64.tar.zst
cd flint-1.0.0-linux-x86_64
./flint --self-test
```

The self-test uses no network and exits with 0 if flint runs and can isolate its processes here. If the processor or the kernel is not one that flint
runs on, it says which, and so does every other start of flint. Nothing is installed outside the folder; delete the folder to remove
flint. Unpacking needs the `zstd` tool.

## Let flint isolate its pages

flint runs each page in a process without network, files or other processes to reach. It makes that isolation from user namespaces, and does not
run without it. If the self-test says that the host refuses them, the message names the setting. Until then every start of flint is
refused with the same message, `flint --version` too:

| The message names | Host | What an administrator does |
|---|---|---|
| `kernel.apparmor_restrict_unprivileged_userns` | Ubuntu 23.10 and later | Adds an AppArmor profile for flint, below |
| `kernel.unprivileged_userns_clone` | Debian and others, if it was turned off | Sets it to 1 |
| `user.max_user_namespaces` | Hardened hosts | Sets it above 0 |
| No setting | Often a container | Lets the container make user namespaces, or runs flint outside it |

### Ubuntu

Ubuntu lets a program use user namespaces only if an AppArmor profile says so. An administrator does this once:

1. Unpack flint into a folder that only root can write to, such as `/opt/flint`. Whoever can replace the program at that path gets what the
   profile grants.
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

flint itself never writes or loads this profile. Setting `kernel.apparmor_restrict_unprivileged_userns` to 0 works too, but takes the protection
from every program on the host.

## Decide what a session may reach

`allowOrigins` lists every origin that a session may load from, the documents and everything in them. Nothing else is requested, redirects included.

- Name the exact origins. There are no wildcards.
- A name that resolves to a private, loopback or link-local address is refused. To reach such a server, list its literal address, as in
  `https://10.1.2.3:8443`. Link-local addresses are always refused.
- An allowed origin can run any script in its pages. Allow only those that you trust with the session's cookies.

flint reads no proxy settings and no other environment variable.

## Certificates

flint trusts the public certificate authorities in `resources/ca-bundle.pem`. For a server with a private authority, name its certificate as
`caBundle` in the configuration; it takes the place of the public ones. There is no way to turn certificate checks off.

## Limit the resources

A session keeps its processes within 512 MiB together: past that the page ends with `RESOURCE_LIMIT`. flint counts this itself, and leaves 32 MiB
free for what a page can take between two counts. To have the kernel hold the bound as well, start flint in a systemd scope:

```sh
systemd-run --user --scope -p MemoryMax=512M -p MemorySwapMax=0 ./flint run --config flint.json
```

flint's own count still comes first there, so a page still ends with `RESOURCE_LIMIT`. Without `MemorySwapMax=0` the kernel moves what is over the bound to
swap. The scope adds nothing where flint works as it should; it is a second fence.

## Keep sessions running

| What happens | What flint does | What you do |
|---|---|---|
| A page crashes, hangs or passes a limit | Ends the page, answers with an error, keeps the session | `navigate` again. Cookies, storage and history are there |
| flint exits with 4, or is killed | Ends every process of the session | Start a new session. Import the last snapshot if you kept one |
| Your program ends | flint sees the end of its input, ends its processes and exits with 0 | |
| The host sends SIGTERM | Ends every process within two seconds | |

A command that failed may have reached the server. flint never repeats it, nor a request that may change something there, so repeat it yourself
only where that does no harm. A GET may reach the server twice, and at most twice, if the connection that it reused was closing.

To go on after a restart, call `exportState` when the session is in a state that you want back, and give the snapshot to `importState` in the
new session.

**A snapshot is as secret as the passwords behind it.** It holds every cookie of the session, unencrypted. Give it only to flint, store it
encrypted, and delete it when the sign-in is over.

## Update and roll back

flint keeps nothing on disk, so an update is another folder:

1. Check and unpack the new archive beside the old folder.
2. Run its self-test. On Ubuntu, the AppArmor profile has to name its path.
3. Start new sessions from the new folder, and let the old ones end.

To roll back, start sessions from the old folder again. Import only snapshots whose `version` the release knows: another is refused, and
changes nothing.
