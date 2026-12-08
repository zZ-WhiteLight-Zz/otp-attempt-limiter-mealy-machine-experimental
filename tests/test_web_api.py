import unittest
import asyncio

from httpx import ASGITransport, AsyncClient

from src.application.session_manager import SessionManager
from src.machine.alphabets import InputSymbol
from src.machine.outputs import OUTPUTS
from src.machine.states import State
from src.machine.transitions import TRANSITIONS
from src.web.app import create_app


class TestWebApi(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.app = create_app()
        self.lifespan = self.app.router.lifespan_context(self.app)
        await self.lifespan.__aenter__()
        self.client = AsyncClient(
            transport=ASGITransport(app=self.app),
            base_url="http://test",
        )

    async def asyncTearDown(self):
        await self.client.aclose()
        await self.lifespan.__aexit__(None, None, None)

    async def test_user_api_never_exposes_generated_code(self):
        response = await self.client.post("/api/user/request-otp")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("generated_otp", response.json())
        self.assertNotIn("otp", response.json())
        self.assertEqual(response.json()["status"]["time_elapsed_seconds"], 0)

        monitor = await self.client.get("/api/developer/monitor")
        code = monitor.json()["generated_otp"]
        self.assertRegex(code, r"^\d{6}$")
        self.assertEqual(monitor.json()["demo_mode_label"], "LOCAL DEMO ONLY")
        self.assertEqual(monitor.json()["time_elapsed_seconds"], 0)

        status = await self.client.get("/api/user/status")
        self.assertEqual(status.status_code, 200)
        self.assertNotIn(code, status.text)
        self.assertNotIn(code, monitor.json()["event_log"].__str__())

    async def test_elapsed_time_api_field_tracks_and_freezes_for_user_and_monitor(self):
        now = [0.0]

        async def never_wake(_delay: float) -> None:
            await asyncio.Future()

        manager = SessionManager(clock=lambda: now[0], sleep=never_wake)
        app = create_app(manager_factory=lambda: manager)
        lifespan = app.router.lifespan_context(app)
        await lifespan.__aenter__()
        client = AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        )
        try:
            initial = await client.get("/api/user/status")
            self.assertIsNone(initial.json()["time_elapsed_seconds"])

            request = await client.post("/api/user/request-otp")
            self.assertEqual(request.json()["status"]["time_elapsed_seconds"], 0)
            self.assertNotIn("generated_otp", request.json())

            now[0] = 37.8
            user_status = await client.get("/api/user/status")
            monitor = await client.get("/api/developer/monitor")
            self.assertEqual(user_status.json()["time_elapsed_seconds"], 37)
            self.assertEqual(monitor.json()["time_elapsed_seconds"], 37)

            code = monitor.json()["generated_otp"]
            now[0] = 48.2
            verified = await client.post(
                "/api/user/verify",
                json={"code": code},
            )
            self.assertEqual(
                verified.json()["status"]["time_elapsed_seconds"],
                48,
            )
            self.assertNotIn(code, verified.text)

            now[0] = 100.0
            stopped_user_status = await client.get("/api/user/status")
            stopped_monitor = await client.get("/api/developer/monitor")
            self.assertEqual(
                stopped_user_status.json()["time_elapsed_seconds"],
                48,
            )
            self.assertEqual(stopped_monitor.json()["time_elapsed_seconds"], 48)
        finally:
            await client.aclose()
            await lifespan.__aexit__(None, None, None)

    async def test_api_verifies_correct_code_and_prevents_reuse(self):
        await self.client.post("/api/user/request-otp")
        code = (
            await self.client.get("/api/developer/monitor")
        ).json()["generated_otp"]

        response = await self.client.post(
            "/api/user/verify",
            json={"code": code},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["last_result"]["output"],
            "GRANT_ACC",
        )
        self.assertNotIn(code, response.text)

        replay = await self.client.post(
            "/api/user/verify",
            json={"code": code},
        )
        self.assertEqual(replay.status_code, 409)

    async def test_monitor_contains_all_machine_definitions(self):
        response = await self.client.get("/api/developer/monitor")
        monitor = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(monitor["states"], [state.value for state in State])
        self.assertEqual(len(monitor["mappings"]), 75)
        self.assertEqual(monitor["failed_attempt_level"], "W0 · 0 failed")
        self.assertTrue(monitor["session_id"])
        expected = {
            (
                state.value,
                symbol.value,
                OUTPUTS[state][symbol].value,
                TRANSITIONS[state][symbol].value,
            )
            for state in State
            for symbol in InputSymbol
        }
        actual = {
            (
                item["state"],
                item["input"],
                item["output"],
                item["next_state"],
            )
            for item in monitor["mappings"]
        }
        self.assertEqual(actual, expected)

    async def test_reset_creates_a_fresh_machine_without_formal_reset_input(self):
        await self.client.post("/api/user/request-otp")
        monitor = (
            await self.client.get("/api/developer/monitor")
        ).json()
        self.assertIsNotNone(monitor["generated_otp"])

        reset = await self.client.post("/api/developer/reset")
        self.assertEqual(reset.status_code, 200)
        self.assertEqual(reset.json()["current_state"], State.IDLE.value)
        self.assertIsNone(reset.json()["generated_otp"])
        self.assertNotEqual(reset.json()["session_id"], monitor["session_id"])

    async def test_frontend_assets_are_served_by_fastapi(self):
        page = await self.client.get("/")
        script = await self.client.get("/static/app.js")
        stylesheet = await self.client.get("/static/styles.css")

        self.assertEqual(page.status_code, 200)
        self.assertIn("OTP attempt limiter", page.text)
        self.assertEqual(script.status_code, 200)
        self.assertEqual(stylesheet.status_code, 200)

    async def test_exact_expiration_is_processed_before_api_verification(self):
        now = [0.0]

        async def never_wake(_delay: float) -> None:
            await asyncio.Future()

        manager = SessionManager(clock=lambda: now[0], sleep=never_wake)
        app = create_app(manager_factory=lambda: manager)
        lifespan = app.router.lifespan_context(app)
        await lifespan.__aenter__()
        client = AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        )
        try:
            await client.post("/api/user/request-otp")
            code = (
                await client.get("/api/developer/monitor")
            ).json()["generated_otp"]
            now[0] = 180.0

            response = await client.post(
                "/api/user/verify",
                json={"code": code},
            )

            self.assertEqual(response.status_code, 200)
            self.assertEqual(
                response.json()["last_result"]["input"],
                InputSymbol.OTP_OK.value,
            )
            self.assertEqual(
                response.json()["last_result"]["output"],
                "NA",
            )
            self.assertEqual(
                response.json()["status"]["current_state"],
                State.EXPIRED_W0.value,
            )
        finally:
            await client.aclose()
            await lifespan.__aexit__(None, None, None)


if __name__ == "__main__":
    unittest.main()
