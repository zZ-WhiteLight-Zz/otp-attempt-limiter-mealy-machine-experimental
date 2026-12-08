import asyncio
from typing import Literal

from src.machine.alphabets import InputSymbol, OutputSymbol
from src.machine.mealy_machine import MachineResult, MealyMachine


TimingStatus = Literal["not-issued", "known"]
TransitionRecord = dict[str, str | int]
MAX_SAFE_INTEGER = 2**53 - 1
TICKS_PER_OTP = 3


class ManualSession:
    """An independent, manually advanced Mealy-machine simulation session."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._machine = MealyMachine()
        self._selected_tick_duration_seconds = 60
        self._frozen_tick_duration_seconds: int | None = None
        self._elapsed_seconds = 0
        self._remaining_seconds: int | None = None
        self._timer_active = False
        self._timing_status: TimingStatus = "not-issued"
        self._active_tick_count = 0
        self._step_count = 0
        self._latest_transition: TransitionRecord | None = None
        self._transition_history: list[TransitionRecord] = []

    async def configure_tick_duration(self, duration_seconds: int) -> None:
        """Set the selected duration before the first successful input."""
        self._validate_tick_duration(duration_seconds)
        async with self._lock:
            self._configure_tick_duration_locked(duration_seconds)

    async def configure_tick_duration_with_snapshot(
        self,
        duration_seconds: int,
    ) -> dict[str, object]:
        """Configure the duration and return its matching session snapshot."""
        self._validate_tick_duration(duration_seconds)
        async with self._lock:
            self._configure_tick_duration_locked(duration_seconds)
            return self._snapshot_locked()

    async def process(self, input_symbol: InputSymbol) -> MachineResult:
        """Process one formal input and update this session's timing metadata."""
        async with self._lock:
            return self._process_locked(input_symbol)

    async def process_with_snapshot(
        self,
        input_symbol: InputSymbol,
    ) -> tuple[MachineResult, dict[str, object]]:
        """Process one input and capture its corresponding snapshot atomically."""
        async with self._lock:
            result = self._process_locked(input_symbol)
            return result, self._snapshot_locked()

    async def reset(self) -> dict[str, object]:
        """Reset the manual simulation without adding a machine input."""
        async with self._lock:
            self._machine = MealyMachine()
            self._frozen_tick_duration_seconds = None
            self._elapsed_seconds = 0
            self._remaining_seconds = None
            self._timer_active = False
            self._timing_status = "not-issued"
            self._active_tick_count = 0
            self._step_count = 0
            self._latest_transition = None
            self._transition_history.clear()
            return self._snapshot_locked()

    def _configure_tick_duration_locked(self, duration_seconds: int) -> None:
        if self._frozen_tick_duration_seconds is not None:
            raise ValueError("The TICK duration is frozen until reset.")
        self._selected_tick_duration_seconds = duration_seconds

    def _process_locked(self, input_symbol: InputSymbol) -> MachineResult:
        result = self._machine.process(input_symbol)

        if self._frozen_tick_duration_seconds is None:
            self._frozen_tick_duration_seconds = (
                self._selected_tick_duration_seconds
            )

        self._step_count += 1
        record: TransitionRecord = {
            "previous_state": result.current_state.value,
            "input": result.input_symbol.value,
            "output": result.output.value,
            "next_state": result.next_state.value,
            "step": self._step_count,
        }
        self._latest_transition = record
        self._transition_history.append(record)

        if result.output == OutputSymbol.SEND_SMS:
            self._start_timer()
        elif result.input_symbol == InputSymbol.TICK and self._timer_active:
            self._advance_timer()

        if result.output in {OutputSymbol.GRANT_ACC, OutputSymbol.LOCK_ACC}:
            self._timer_active = False

        return result

    async def snapshot(self) -> dict[str, object]:
        """Return a JSON-friendly snapshot of machine, timing, and history."""
        async with self._lock:
            return self._snapshot_locked()

    def _start_timer(self) -> None:
        frozen_duration = self._frozen_tick_duration_seconds
        if frozen_duration is None:
            raise RuntimeError("The TICK duration was not frozen.")

        total_validity = frozen_duration * TICKS_PER_OTP
        self._timing_status = "known"
        self._elapsed_seconds = 0
        self._remaining_seconds = total_validity
        self._timer_active = True
        self._active_tick_count = 0

    def _advance_timer(self) -> None:
        frozen_duration = self._frozen_tick_duration_seconds
        if frozen_duration is None or self._remaining_seconds is None:
            raise RuntimeError("An active timer has incomplete timing metadata.")

        total_validity = frozen_duration * TICKS_PER_OTP
        self._active_tick_count = min(
            self._active_tick_count + 1,
            TICKS_PER_OTP,
        )
        self._elapsed_seconds = min(
            total_validity,
            self._elapsed_seconds + frozen_duration,
        )
        self._remaining_seconds = max(
            0,
            total_validity - self._elapsed_seconds,
        )
        if self._active_tick_count == TICKS_PER_OTP:
            self._timer_active = False

    def _snapshot_locked(self) -> dict[str, object]:
        frozen_duration = self._frozen_tick_duration_seconds
        return {
            "current_state": self._machine.current_state.value,
            "selected_tick_duration_seconds": (
                self._selected_tick_duration_seconds
            ),
            "frozen_tick_duration_seconds": frozen_duration,
            "total_validity_seconds": (
                frozen_duration * TICKS_PER_OTP
                if frozen_duration is not None
                else None
            ),
            "elapsed_seconds": self._elapsed_seconds,
            "remaining_seconds": self._remaining_seconds,
            "timer_active": self._timer_active,
            "timing_status": self._timing_status,
            "active_tick_count": self._active_tick_count,
            "step_count": self._step_count,
            "latest_transition": (
                dict(self._latest_transition)
                if self._latest_transition is not None
                else None
            ),
            "transition_history": [
                dict(record) for record in self._transition_history
            ],
        }

    @staticmethod
    def _validate_tick_duration(duration_seconds: int) -> None:
        if (
            type(duration_seconds) is not int
            or duration_seconds <= 0
            or duration_seconds * TICKS_PER_OTP > MAX_SAFE_INTEGER
        ):
            raise ValueError(
                "TICK duration must be a positive whole number whose "
                "three-TICK validity fits in JavaScript's safe integer range."
            )
