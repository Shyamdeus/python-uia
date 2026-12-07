from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from importlib.metadata import version
from secrets import compare_digest
from typing import Annotated, Literal

from anyio import create_task_group
from fastapi import (
    APIRouter,
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Request,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .models import (
    ActionResult,
    Capability,
    ErrorCode,
    Expectation,
    Inventory,
    JobResult,
    Profile,
    SessionInfo,
    UIAError,
)
from .page import UIAPage
from .runtime import UIA, Session


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NewProfile(RequestModel):
    alias: str = Field(min_length=1, max_length=100)


class NewSession(RequestModel):
    profile_id: str | None = None


class Navigation(RequestModel):
    url: str = Field(min_length=1, max_length=4_096)


class Command(RequestModel):
    action: Capability
    value: str | bool | None = None
    expect: Expectation | None = None

    @model_validator(mode="after")
    def validate_value(self) -> "Command":
        if self.action == Capability.UPLOAD:
            raise ValueError("Attach local files through the Python SDK.")
        if self.action in (Capability.FILL, Capability.SELECT, Capability.PRESS):
            if not isinstance(self.value, str):
                raise ValueError("This action requires a text value.")
        elif self.action == Capability.CHECK:
            if self.value is not None and not isinstance(self.value, bool):
                raise ValueError("Check accepts a Boolean value.")
        elif self.value is not None:
            raise ValueError("Click does not take a value.")
        return self


class Action(Command):
    uia_id: str


class Step(Command):
    role: str
    name: str
    scope: str | None = None
    in_viewport: bool | None = None

    @model_validator(mode="after")
    def validate_workflow_step(self) -> "Step":
        if self.action in (Capability.CLICK, Capability.PRESS) and self.expect is None:
            raise ValueError("Workflow click and press steps require an expected outcome.")
        return self


class Workflow(Navigation):
    profile_id: str
    steps: list[Step] = Field(min_length=1, max_length=50)
    ready: Expectation | None = None


class JobStatus(BaseModel):
    job_id: str
    state: Literal["pending", "completed", "failed", "cancelled"]
    result: JobResult | None = None


async def execute(page: UIAPage, uia_id: str, command: Command) -> ActionResult:
    match command.action:
        case Capability.CLICK:
            return await page.click(uia_id, expect=command.expect)
        case Capability.FILL:
            return await page.fill(uia_id, str(command.value), expect=command.expect)
        case Capability.SELECT:
            return await page.select(uia_id, str(command.value), expect=command.expect)
        case Capability.CHECK:
            return await page.check(uia_id, command.value is not False, expect=command.expect)
        case Capability.PRESS:
            return await page.press(uia_id, str(command.value), expect=command.expect)
        case Capability.UPLOAD:
            raise HTTPException(422, "Attach local files through the Python SDK.")


def navigate_url(url: str) -> str:
    from urllib.parse import urlsplit

    try:
        address = urlsplit(url)
        if address.scheme in ("http", "https") and address.hostname:
            return url
    except ValueError:
        pass
    raise HTTPException(422, "Provide an HTTP or HTTPS URL.")


def create_app(runtime: UIA, *, token: str) -> FastAPI:
    if len(token) < 24 or not token.isascii() or any(character.isspace() for character in token):
        raise ValueError("Set a bearer token of at least 24 ASCII characters with no spaces.")

    def allowed(header: str | None) -> bool:
        scheme, _, supplied = (header or "").partition(" ")
        return scheme.lower() == "bearer" and compare_digest(supplied.encode(), token.encode())

    def authenticate(authorization: Annotated[str | None, Header()] = None) -> None:
        if not allowed(authorization):
            raise HTTPException(
                401, "Valid bearer token required.", headers={"WWW-Authenticate": "Bearer"}
            )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        async with runtime:
            yield

    app = FastAPI(
        title="Python UIA",
        version=version("python-uia"),
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
    routes = APIRouter(prefix="/v1", dependencies=[Depends(authenticate)])

    @app.exception_handler(UIAError)
    async def handle_error(_: Request, exc: UIAError) -> JSONResponse:
        if exc.code in (
            ErrorCode.PROFILE_NOT_FOUND,
            ErrorCode.SESSION_NOT_FOUND,
            ErrorCode.PAGE_CLOSED,
        ):
            status = 404
        elif exc.code == ErrorCode.ACTION_TIMEOUT:
            status = 408
        else:
            status = 409
        return JSONResponse({"code": exc.code, "detail": str(exc)}, status_code=status)

    @routes.get("/schema")
    async def schema() -> dict[str, object]:
        return app.openapi()

    @routes.get("/profiles")
    async def profiles() -> tuple[Profile, ...]:
        return runtime.list_profiles()

    @routes.post("/profiles", status_code=201)
    async def add_profile(body: NewProfile) -> Profile:
        try:
            return runtime.create_profile(body.alias)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @routes.delete("/profiles/{profile_id}", status_code=204)
    async def delete_profile(profile_id: str) -> None:
        runtime.delete_profile(profile_id)

    @routes.get("/sessions")
    async def sessions() -> tuple[SessionInfo, ...]:
        return runtime.list_sessions()

    @routes.post("/sessions", status_code=201)
    async def open_session(body: NewSession) -> SessionInfo:
        return (await runtime.open_session(body.profile_id)).info

    @routes.post("/sessions/{session_id}/save", status_code=204)
    async def save_session(session_id: str) -> None:
        await runtime.save_session(session_id)

    @routes.delete("/sessions/{session_id}", status_code=204)
    async def close_session(session_id: str) -> None:
        await runtime.close_session(session_id)

    page_path = "/sessions/{session_id}/pages/{page_id}"

    def page_for(session_id: str, page_id: str) -> UIAPage:
        return runtime.get_session(session_id).get_page(page_id)

    @routes.post("/sessions/{session_id}/pages", status_code=201)
    async def open_page(session_id: str) -> dict[str, str]:
        page = await runtime.get_session(session_id).new_page()
        return {"page_id": page.page_id}

    @routes.delete(page_path, status_code=204)
    async def close_page(session_id: str, page_id: str) -> None:
        await runtime.get_session(session_id).close_page(page_id)

    @routes.post(page_path + "/navigate", status_code=204)
    async def navigate(session_id: str, page_id: str, body: Navigation) -> None:
        await page_for(session_id, page_id).goto(navigate_url(body.url))

    @routes.get(page_path + "/inventory")
    async def inventory(session_id: str, page_id: str, fresh: bool = False) -> Inventory:
        return await page_for(session_id, page_id).scan(fresh=fresh)

    @routes.post(page_path + "/actions")
    async def action(session_id: str, page_id: str, body: Action) -> ActionResult:
        return await execute(page_for(session_id, page_id), body.uia_id, body)

    @routes.post("/jobs", status_code=202)
    async def start_job(body: Workflow) -> JobStatus:
        url = navigate_url(body.url)

        async def workflow(session: Session) -> list[ActionResult]:
            page = await session.new_page()
            await page.goto(url)
            if body.ready is not None:
                await page.wait_for(body.ready)
            results: list[ActionResult] = []
            for step in body.steps:
                element = await page.find(
                    role=step.role, name=step.name, scope=step.scope, in_viewport=step.in_viewport
                )
                result = await execute(page, element.uia_id, step)
                results.append(result.require_verified())
            return results

        try:
            job = runtime.submit_job(body.profile_id, workflow)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return JobStatus(job_id=job.job_id, state="pending")

    @routes.get("/jobs/{job_id}")
    async def job_status(job_id: str) -> JobStatus:
        try:
            result = runtime.get_job(job_id).result
        except KeyError as exc:
            raise HTTPException(404, "Job not found.") from exc
        return JobStatus(job_id=job_id, state=result.status if result else "pending", result=result)

    @routes.delete("/jobs/{job_id}", status_code=202)
    async def cancel_job(job_id: str) -> dict[str, bool]:
        try:
            return {"cancel_requested": runtime.cancel_job(job_id)}
        except KeyError as exc:
            raise HTTPException(404, "Job not found.") from exc

    @app.websocket("/v1" + page_path + "/events")
    async def events(socket: WebSocket, session_id: str, page_id: str) -> None:
        if not allowed(socket.headers.get("authorization")):
            await socket.close(code=1008)
            return
        try:
            page = page_for(session_id, page_id)
        except UIAError:
            await socket.close(code=1008)
            return
        await socket.accept()

        async with create_task_group() as tasks:

            async def send_changes() -> None:
                close_code = 1000
                try:
                    try:
                        async for change in page.changes():
                            await socket.send_json(change.model_dump(mode="json"))
                    except UIAError:
                        close_code = 1011
                    with suppress(WebSocketDisconnect):
                        await socket.close(code=close_code)
                except WebSocketDisconnect:
                    return
                finally:
                    tasks.cancel_scope.cancel()

            tasks.start_soon(send_changes)
            try:
                while (await socket.receive())["type"] != "websocket.disconnect":
                    continue
            finally:
                tasks.cancel_scope.cancel()

    app.include_router(routes)
    return app
