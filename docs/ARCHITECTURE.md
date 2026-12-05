# Experimental Implementation Architecture

**Repository:** Experimental extension of the Group 5 OTP attempt-limiting Mealy machine  
**Formal-model source of record:** Part 1 academic repository  
**Status:** The formal machine is retained; adapter contracts and the one-event coordinator are experimental code.

> **Scope boundary:** The adapter contracts, coordinator, and their integration tests are included only as a separate experiment. They are not additional features required by the submitted proposal and do not alter the formal machine. The Part 1 repository remains the official academic implementation.

## 1. Architectural goal

The purpose of this repository is to explore a software boundary around the existing Mealy machine. The automaton remains the central formal component. The experimental surrounding code demonstrates one possible way of obtaining discrete machine inputs and forwarding the resulting machine output to another component.

The machine core must not depend on the CLI, adapter interfaces, integration coordinator, SMS gateway, OTP provider, timer service, database, or network connection.

## 2. Component overview

```mermaid
flowchart TD
    A[User or simulated external event source]
    B[Experimental InputAdapter contract]
    C[Experimental IntegrationCoordinator]
    D[Unchanged Mealy Machine Core]
    E[MachineResult]
    F[Experimental OutputAdapter contract]
    G[Simulated or future external action]

    A --> B
    B --> C
    C --> D
    D --> E
    E --> F
    F --> G
```

The diagram represents an experimental integration boundary, not a production deployment. The current repository implements the Protocol contracts and coordinator. Tests use simulated adapters. No actual external service is connected.

## 3. Formal Mealy machine core

**Location:** `src/machine/`

| File | Responsibility |
|---|---|
| `states.py` | Defines the 15 formal states. |
| `alphabets.py` | Defines the 5 input symbols and 6 output symbols. |
| `transitions.py` | Encodes the transition function, `δ`, with 75 state/input entries. |
| `outputs.py` | Encodes the output function, `λ`, with 75 state/input entries. |
| `mealy_machine.py` | Maintains the current formal state and combines `δ` and `λ` for each input. |

The formal six-tuple remains `M = (Q, Σ, Δ, δ, λ, q0)`. The state set, alphabets, transition table, and output table are the same as those in Part 1. This experimental layer does not add formal states, input symbols, output symbols, or transitions.

### Processing order

For current state `q` and input `a`, the controller:

1. Retains the pre-transition state `q`.
2. Calculates `output = λ(q, a)`.
3. Calculates `next_state = δ(q, a)`.
4. Updates the current state to `next_state`.
5. Returns a `MachineResult` containing the previous state, input, output, and next state.

Both mathematical functions use the same pre-transition state and input. The state is updated only after both results have been determined.

## 4. CLI simulator

**Location:** `src/simulator/cli.py`  
**Entry point:** `main.py`

The CLI:

- Displays the five valid machine input symbols.
- Accepts a symbol and normalizes its letter case.
- Rejects invalid text without processing a transition.
- Calls the same `MealyMachine` core used by the tests.
- Displays the pre-transition state, input, output, output meaning, and next state.
- Stops when the user enters `EXIT` or `QUIT`; these are CLI commands, not machine input symbols.

The CLI calls the core directly. It does not use the experimental integration coordinator.

## 5. Experimental adapter contracts

**Location:** `src/interfaces/`

These Python Protocol definitions specify a possible interface. They do not implement real external services.

### InputAdapter

The Protocol specifies:

```python
next_input() -> InputSymbol | None
```

An implementation returns one valid machine input or `None` when no event is available. `None` is not part of the machine's input alphabet and must not be passed to the machine.

A future source could be a user interface, an existing OTP comparator, or an external timer. The adapter's role is to translate an external event into one of the five formal input symbols. It must not change the machine state or maintain a separate failed-attempt count.

### OutputAdapter

The Protocol specifies:

```python
handle_output(result: MachineResult) -> None
```

The full `MachineResult` is supplied so a handler can inspect the previous state, input symbol, output symbol, and next state.

| Output | Intended interpretation in the model |
|---|---|
| `SEND_SMS` | Ask the assumed OTP issuance component to issue/deliver an OTP; the external timing component is assumed to manage the validity interval. |
| `GRANT_ACC` | Grant access after successful verification. |
| `DENY` | Deny the current authentication attempt. |
| `LOCK_WARN` | Deny the attempt and issue a warning. |
| `LOCK_ACC` | Deny the attempt, issue a notification, and lock the account. |
| `NA` | Take no additional action. |

The Protocol is only a contract. No production output handler is implemented.

## 6. Experimental integration coordinator

**Location:** `src/integration/coordinator.py`

The `IntegrationCoordinator` receives three dependencies:

- A `MealyMachine` instance.
- An `InputAdapter` implementation.
- An `OutputAdapter` implementation.

Its `process_next_event()` method performs one event cycle:

1. Calls the input adapter's `next_input()`.
2. Returns `None` without changing the machine if no event is available.
3. Passes a valid event to `MealyMachine.process()`.
4. Passes the resulting `MachineResult` to the output adapter.
5. Returns the `MachineResult` to the caller.

It does not contain a background loop, timer, retry counter, OTP parser, or separate authentication decision logic. The caller controls when another event is requested.

The integration tests use simulated adapters that provide predetermined symbols and record results. They do not send SMS messages or interact with external services.

## 7. External timing boundary

The mathematical machine does not count time. `T3`, `T2`, and `T1` are represented by states. The assumed external timing component supplies a `TICK` input after each 60-second interval while an OTP is active.

The current repository does not implement a real timer service. Tests provide `TICK` manually as a discrete input. Any real timer, event scheduling, stale-event handling, or synchronization behavior would be separate external work and is not demonstrated by the current coordinator tests.

## 8. Current limitations and non-goals

The current experimental implementation does not include:

- Real OTP generation or OTP-string comparison.
- SMS delivery or a telecom gateway.
- A real clock, countdown, scheduler, or background timer.
- Database persistence or physical network sockets.
- Real notification delivery, access granting, or account locking.
- An unlock, reset, or new-session event.

`VERIFIED` and `LOCKED` remain absorbing because that is what the formal tables define. Adding session reset or unlock behavior would require an explicit change to the formal input alphabet and transition/output tables and must not be introduced into the academic model without instructor approval.

## 9. Source layout

```text
src/
├── machine/
│   ├── states.py
│   ├── alphabets.py
│   ├── transitions.py
│   ├── outputs.py
│   └── mealy_machine.py
├── simulator/
│   └── cli.py
├── interfaces/
│   ├── input_adapter.py
│   └── output_adapter.py
└── integration/
    └── coordinator.py

tests/
├── test_transitions.py
├── test_outputs.py
├── test_mealy_machine.py
├── test_cli.py
├── test_scenarios.py
└── test_integration.py
```

## 10. Related formal documentation

- [Formal specification](FORMAL_SPECIFICATION.md) — the formal six-tuple, states, alphabets, transition/output tables, and limitations.
- [Complete state diagram](STATE_DIAGRAM.md) — the 15 states and 75 mappings.
- [Presentation-friendly state diagram](PRESENTATION_STATE_DIAGRAM.md) — the same formal model in a less crowded view.
- [Validation results](VALIDATION.md) — core validation and experimental integration-test results.
