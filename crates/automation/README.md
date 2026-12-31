# flint_automation

The commands of a browser as data: what each gets in each state of a session, what the page is asked for it, what its answers mean, and
the texts of the results.

It is a part of [flint](https://github.com/jowharshamshiri/flint), a headless web browser engine, made for that program alone: its interface can change with every
version of flint.

```sh
rack add flint_automation
```

The commands are named by `flint_wire`, so add that too:

```rattle
use flint_automation::state::{Admission, State, admit};
use flint_wire::envelope::Method;

/// Whether a session that is still loading a page can be closed.
fn closes_while_loading() -> bool {
    admit(State::Loading, Method::Close) == Admission::Run
}
```

Nothing here reads a pipe or a clock: the program that uses it does. The first page of the crate's reference says what each module holds.

## Proof

The crate is `#![total]`: every function ends, never panics and stays in bounds, for all input. `specs/Allows.antt` limits it to allocating memory: it
makes no system call.

## Licence

Apache-2.0.
