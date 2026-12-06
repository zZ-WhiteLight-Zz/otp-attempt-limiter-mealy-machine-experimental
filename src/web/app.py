from contextlib import asynccontextmanager
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import AsyncIterator

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from src.application.session_manager import (
    SessionConflict,
    SessionManager,
)
from src.machine.alphabets import OutputSymbol
from src.machine.mealy_machine import MachineResult
from src.web.schemas import (
    ActionResponse,
    MachineResultResponse,
    MonitorResponse,
    UserStatusResponse,
    VerifyRequest,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app(
    manager_factory: Callable[[], SessionManager] = SessionManager,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        manager = manager_factory()
        application.state.session_manager = manager
        try:
            yield
        finally:
            await manager.shutdown()

    application = FastAPI(
        title="OTP Attempt Limiter — Local Demonstrator",
        description=(
            "Local-only OTP and account-lockout demonstration. "
            "Not for production authentication."
        ),
        lifespan=lifespan,
    )
    application.mount(
        "/static",
        StaticFiles(directory=STATIC_DIR),
        name="static",
    )

    @application.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @application.post(
        "/api/user/request-otp",
        response_model=ActionResponse,
    )
    async def request_otp(request: Request) -> ActionResponse:
        manager = _manager(request)
        status, result = await _run_action(manager.request_otp)
        message = (
            "A simulated OTP was issued."
            if result.output == OutputSymbol.SEND_SMS
            else "The request was ignored by the current machine state."
        )
        return _action_response(message, status, result)

    @application.post("/api/user/resend", response_model=ActionResponse)
    async def resend(request: Request) -> ActionResponse:
        manager = _manager(request)
        status, result = await _run_action(manager.resend)
        message = (
            "A replacement simulated OTP was issued."
            if result.output == OutputSymbol.SEND_SMS
            else "No replacement was issued in the current machine state."
        )
        return _action_response(message, status, result)

    @application.post("/api/user/verify", response_model=ActionResponse)
    async def verify(
        body: VerifyRequest,
        request: Request,
    ) -> ActionResponse:
        manager = _manager(request)
        try:
            status, result = await manager.verify(body.code)
        except SessionConflict as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

        messages = {
            OutputSymbol.GRANT_ACC: "OTP accepted; demo access granted.",
            OutputSymbol.DENY: "OTP incorrect; attempt denied.",
            OutputSymbol.LOCK_WARN: (
                "OTP incorrect; warning issued that one attempt remains."
            ),
            OutputSymbol.LOCK_ACC: "OTP incorrect; demo account locked.",
        }
        message = messages.get(
            result.output,
            "The machine did not accept an authentication action.",
        )
        if status["otp_status"] == "expired":
            message = "OTP expired; the machine ignored the verification input."
        return _action_response(message, status, result)

    @application.get(
        "/api/user/status",
        response_model=UserStatusResponse,
    )
    async def user_status(request: Request) -> UserStatusResponse:
        manager = _manager(request)
        try:
            status = await manager.user_status()
        except SessionConflict as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        return UserStatusResponse(**status)

    @application.get(
        "/api/developer/monitor",
        response_model=MonitorResponse,
    )
    async def developer_monitor(request: Request) -> MonitorResponse:
        manager = _manager(request)
        try:
            monitor = await manager.developer_monitor()
        except SessionConflict as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        return MonitorResponse(**monitor)

    @application.post(
        "/api/developer/reset",
        response_model=MonitorResponse,
    )
    async def developer_reset(request: Request) -> MonitorResponse:
        manager = _manager(request)
        try:
            monitor = await manager.reset()
        except SessionConflict as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        return MonitorResponse(**monitor)

    return application


def _manager(request: Request) -> SessionManager:
    return request.app.state.session_manager


async def _run_action(
    action: Callable[
        [],
        Awaitable[tuple[dict[str, object], MachineResult]],
    ],
) -> tuple[dict[str, object], MachineResult]:
    try:
        return await action()
    except SessionConflict as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


def _action_response(
    message: str,
    status: dict[str, object],
    result: MachineResult,
) -> ActionResponse:
    serialized_result = MachineResultResponse(
        previous_state=result.current_state.value,
        input=result.input_symbol.value,
        output=result.output.value,
        next_state=result.next_state.value,
    )
    return ActionResponse(
        message=message,
        status=UserStatusResponse(**status),
        last_result=serialized_result,
    )


app = create_app()
