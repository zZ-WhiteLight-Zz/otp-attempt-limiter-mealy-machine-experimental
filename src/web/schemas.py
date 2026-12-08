from pydantic import BaseModel


class VerifyRequest(BaseModel):
    code: str


class MachineResultResponse(BaseModel):
    previous_state: str
    input: str
    output: str
    next_state: str


class UserStatusResponse(BaseModel):
    current_state: str
    authenticated: bool
    locked: bool
    otp_status: str
    timer_phase: str
    tick_count: int
    time_remaining_seconds: int | None
    time_until_next_tick_seconds: int | None
    time_elapsed_seconds: int | None


class ActionResponse(BaseModel):
    message: str
    status: UserStatusResponse
    last_result: MachineResultResponse | None


class MonitorResponse(UserStatusResponse):
    session_id: str
    failed_attempt_level: str
    demo_mode_label: str
    generated_otp: str | None
    last_result: MachineResultResponse | None
    output_actions: list[dict[str, str]]
    event_log: list[dict[str, object]]
    states: list[str]
    mappings: list[dict[str, str]]
