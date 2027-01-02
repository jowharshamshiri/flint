# Operator guide

How to install flint, decide what it may reach, and keep it running. [api-reference.md](api-reference.md) has the protocol.

> flint is built with Rattle, which its authors describe as a research release that has not been audited. Use flint with sites that you control
> or are authorized to use, not for browsing the open web.

## What the host needs

- An x86-64 processor with AVX2. Intel's have it since 2013 and AMD's since 2015, but for some low-cost models.
- Linux 6.8 or later, with user namespaces and seccomp for ordinary users. No root, display, browser, language runtime or package manager.
- 512 MiB of memory for each session, or what its configuration's `limits` says.
- A hard limit of the stack (`ulimit -H -s`) of 16 MiB or more, or none, which is Linux's default. The soft limit may be lower: flint sets its
  own.

No process of flint that holds a page's data leaves a core dump, whatever the limit of core dumps and `kernel.core_pattern` are, so neither
needs a setting.

## Install

flint is installed with [rack](https://rattlerack.com/install) 0.458 or later, which builds it on your computer from its source. The apt package of an older
rack refuses `--system`. On Ubuntu 24.04, get the tools that the build needs:

```sh
sudo apt-get install --no-install-recommends curl make cmake pkg-config patch perl xz-utils
```

Then, on Ubuntu 23.10 and later, install flint for the whole computer, with [leave to isolate its pages](#ubuntu), without which Ubuntu does not let it run:

```sh
sudo rack install --system --allow-user-namespaces flint
```

On any other Linux, install it for you alone:

```sh
rack install flint
```

Then see that it runs:

```sh
flint --self-test
```

- **What a build takes.** About ten minutes on 4 processors, 11 GiB of free memory and 5 GB of disk. rack takes the results of the proofs that its registry checked and
  published with flint, and checks here what has none. The first install downloads 1.6 GB beside rack's own toolchain of 0.9 GB. If a tool, the processor or the
  kernel is not enough, it stops and names what is missing. It refuses a download whose SHA-256 is not the one in the source.
- **The self-test** uses no network and exits with 0 if flint runs and can isolate its processes here. If the processor or the kernel is not one that flint
  runs on, it says which, and so does every other start of flint.
- **Where it is.** rack keeps all of flint in one folder, and puts the command `flint` on your `PATH`. `rack install --list` says whether a file of it
  was changed.

### From a clone

With `git` as well:

```sh
git clone --branch v0.1311.77681 https://github.com/jowharshamshiri/flint.git
rack install --path flint/crates/flint
```

This takes about an hour on 4 processors and 20 GiB of free memory, by estimate, since nothing of flint is taken on trust: every
proof of it and of its libraries is checked on your computer.

## Let flint isolate its pages

flint runs each page in a process without network, files or other processes to reach. It makes that isolation from user namespaces, and does not
run without it. If the self-test says that the host refuses them, the message names the setting. Until then every start of flint is
refused with the same message, `flint --version` too:

| The message names | Host | What an administrator does |
|---|---|---|
| `kernel.apparmor_restrict_unprivileged_userns` | Ubuntu 23.10 and later | Installs flint for the whole computer, with leave for it, below |
| `kernel.unprivileged_userns_clone` | Debian and others, if it was turned off | Sets it to 1 |
| `user.max_user_namespaces` | Hardened hosts | Sets it above 0 |
| No setting | Often a container | Lets the container make user namespaces, or runs flint outside it |

### Ubuntu

Ubuntu lets a program use user namespaces only if an AppArmor profile names it, which is safe only for a program that root alone can change. So install flint for the
whole computer:

```sh
sudo rack install --system --allow-user-namespaces flint
flint --self-test
```

You build it, with your own rights, and root puts it in place: its files in `/opt/rattlerack/programs/flint/`, the command in `/usr/local/bin/`, and the
profile in `/etc/apparmor.d/rack-flint`. root runs only a rack that nobody else can change. The one from apt is; for another, rack says how to give root a copy.

flint itself never writes or loads the profile. Setting `kernel.apparmor_restrict_unprivileged_userns` to 0 works too, but takes the protection
from every program on the host.

## Decide what a session may reach

`allowOrigins` lists every origin that a session may load from, the documents and everything in them. Nothing else is requested, redirects included.

- Name the exact origins. There are no wildcards.
- A name that resolves to a private, loopback or link-local address is refused. To reach such a server, list its literal address, as in
  `https://10.1.2.3:8443`. Link-local addresses are always refused.
- An allowed origin can run any script in its pages. Allow only those that you trust with the session's cookies.

### See what a page lacks

A page that takes its scripts, styles, fonts or pictures from an origin that is not listed goes on without them, and may look bare or do nothing. `info` says which
origins those are:

```json
"refused": {"origins": [{"origin": "https://cdn.example", "kinds": ["script", "font"]}, {"origin": "https://metrics.example", "kinds": ["fetch"]}], "more": 0}
```

**An origin in this list is what the page wishes, and no advice.** Whoever adds it to `allowOrigins` lets the page speak with it, and a script from there runs as the
page's own. Here the first may be what the page needs to work, and the second what it can well do without.

- `kinds` are `document`, for where a page wanted to go, `script`, `style`, `image`, `font` and `fetch`.
- The list is of all pages of the session since your last `navigate`, `back`, `forward` or `reload`. Where a page goes on by itself, as in a sign-in, it goes on too.
- It has 64 origins at the most. `more` counts the requests to others. Without any it is there too, empty.
- Nothing is added while the page is handed over to its user: a script can put what he types into the name of a host.
- Of a page that another [opened](api-reference.md#opened-pages), nothing is added once its user pressed or typed something in it.
- A frame of another origin is shown in no case, so its origin is not in the list.

flint reads no proxy settings and no other environment variable.

## Certificates

flint trusts the public certificate authorities in `resources/ca-bundle.pem` of its folder. For a server with a private authority, name its certificate as
`caBundle` in the configuration; it takes the place of the public ones. There is no way to turn certificate checks off.

## Time zone and language

A page gets the time zone and the language that the configuration names as `timeZone` and `locale`, and without them UTC and `en-US`. flint does not look at
the computer's own settings, so the same configuration gives the same page everywhere. Governments change their clocks at short notice: the time zones are
those of the release that you have, and a newer release has newer ones.

## Limit the resources

A session keeps its processes within 512 MiB together: past that the page ends with `RESOURCE_LIMIT`. `"limits": {"memoryMiB": 1024}` in the
configuration gives it more, up to 2048. flint does not ask whether the computer has that much: see that it does, for all the sessions that run at once. flint counts this itself, and leaves 32 MiB
free for what a page can take between two counts. To have the kernel hold the bound as well, start flint in a systemd scope of the same size:

```sh
systemd-run --user --scope -p MemoryMax=512M -p MemorySwapMax=0 flint run --config flint.json
```

flint's own count still comes first there, so a page still ends with `RESOURCE_LIMIT`. Without `MemorySwapMax=0` the kernel moves what is over the bound to
swap. The scope adds nothing where flint works as it should; it is a second fence.

Keep flint's folder on a disk, and not on a tmpfs such as `/dev/shm` and, on some systems, `/tmp`: there each page takes 5.2 MiB more, since it has to
read the texts and orders of all languages as it opens, and not one when a script first asks for it.

### Large sites

Most pages load within the limits that a session has if you say nothing. For large sites, give it these:

```json
"timeoutMs": 60000,
"limits": {"memoryMiB": 1024, "scriptMiB": 32, "requests": 1024, "styleSheets": 400, "timers": 1024, "taskSteps": 40000000}
```

Tried with recordings of 24 pages, one at a time: 5 of them pass a limit without this, and none does with it.

| Member | What asked for it | What it costs |
|---|---|---|
| `memoryMiB`, `scriptMiB`, `styleSheets` | One page, which does not load unless all three are raised. It took 489 MiB, which is over what a session of 512 MiB lets its pages have | The memory, where a page takes it. A page that takes little has no more than before |
| `requests` | The same page: without this some of its requests fail | Little |
| `timers` | Three pages with more than 256 timers pending at once. They load without this, and a script of theirs gets a QuotaExceededError | Little |
| `taskSteps` | One page, a script of which takes between 20 and 30 million steps. It loads without this, and lacks what that script would have done | Time: 40,000,000 steps of a plain loop take 5 to 11 seconds, in which the page answers nothing |
| `timeoutMs` | One page that takes about half a minute to load | A command that gets no answer takes longer to say so |

Raise `heapMiB` and `decodedMiB` only if the console names them: none of these pages came to them. A page that passes a limit says which in the console.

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

## Update, roll back and remove

To update flint, install it again:

```sh
rack install flint
flint --self-test
```

rack puts the new version in place of the whole old one. If the build fails, the old one stays. Sessions that run go on with the version that they were
started with. For flint installed with `--system`, give the same options again: without `--allow-user-namespaces` rack takes the profile away.

To roll back, install the older version by its number, `rack install flint@VERSION`. From a clone, check out the version's tag and install that.
Import only snapshots whose `version` the release knows: another is refused, and changes nothing.

To remove flint, with its command and all its files:

```sh
rack uninstall flint                  # or: sudo rack uninstall --system flint
```

flint itself keeps nothing on disk. rack keeps the results of the proofs, about 5 GB after an install by name, so that a later build need not fetch them again, and
`rack uninstall` leaves them there. `rack proofs remove --all` removes them, and with them the results of every other project on the computer.

Of a build from a clone, rack also keeps what it downloaded, 200 MB of archives and 490 MB unpacked. `rack cache list` shows it with the clone's path, and
`rack cache prune --project PATH` removes it.
