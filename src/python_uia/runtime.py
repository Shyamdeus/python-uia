import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from uuid import uuid4

from filelock import FileLock
from platformdirs import user_data_path
from playwright.async_api import Browser, BrowserContext, Error, Playwright, Route, async_playwright

from .filtering import FilterPolicy
from .models import ErrorCode, JobResult, Profile, SessionInfo, UIAError
from .page import UIAPage
from .profiles import ProfileStore


class Session:
    def __init__(
        self,
        context: BrowserContext,
        profile_id: str | None,
        timeout_ms: int,
        profile_lock: FileLock | None,
    ) -> None:
        self.session_id = uuid4().hex
        self.profile_id = profile_id
        self._context = context
        self._timeout_ms = timeout_ms
        self._profile_lock = profile_lock
        self._operation = asyncio.Lock()
        self._pages: dict[str, UIAPage] = {}
        self._closed = False

    @property
    def info(self) -> SessionInfo:
        return SessionInfo(session_id=self.session_id, profile_id=self.profile_id)

    async def new_page(self) -> UIAPage:
        async with self._operation:
            if self._closed:
                raise UIAError(ErrorCode.SESSION_NOT_FOUND, "This session is closed.")
            page = await self._context.new_page()
            wrapped = UIAPage(
                page, self._operation, self.session_id, self.profile_id, self._timeout_ms
            )
            self._pages[wrapped.page_id] = wrapped
            return wrapped

    def get_page(self, page_id: str) -> UIAPage:
        page = self._pages.get(page_id)
        if page is None or page._closed or page._page.is_closed():
            raise UIAError(ErrorCode.PAGE_CLOSED, "Page not found in this session.")
        return page

    async def close_page(self, page_id: str) -> None:
        await self.get_page(page_id).close()
        self._pages.pop(page_id, None)

    async def _close(self) -> None:
        async with self._operation:
            if self._closed:
                return
            self._closed = True
            try:
                for page in tuple(self._pages.values()):
                    with suppress(Error):
                        await page._close()
            finally:
                self._pages.clear()
                try:
                    await self._context.close()
                finally:
                    if self._profile_lock is not None:
                        self._profile_lock.release()


Workflow = Callable[[Session], Awaitable[object]]


@dataclass(frozen=True)
class Job:
    job_id: str
    profile_id: str
    _task: asyncio.Task[JobResult]

    @property
    def result(self) -> JobResult | None:
        if self._task.cancelled():
            return JobResult(job_id=self.job_id, profile_id=self.profile_id, status="cancelled")
        return self._task.result() if self._task.done() else None

    async def wait(self) -> JobResult:
        try:
            return await asyncio.shield(self._task)
        except asyncio.CancelledError:
            if self._task.cancelled():
                return JobResult(job_id=self.job_id, profile_id=self.profile_id, status="cancelled")
            raise


class UIA:
    def __init__(
        self,
        *,
        headless: bool = True,
        channel: str | None = None,
        profiles_dir: str | Path | None = None,
        timeout_ms: int = 10_000,
        filtering: FilterPolicy | None = None,
        max_concurrency: int = 3,
        max_jobs: int = 64,
    ) -> None:
        if not 1 <= timeout_ms <= 300_000:
            raise ValueError("timeout_ms must be between 1 and 300000.")
        if not 1 <= max_concurrency <= max_jobs:
            raise ValueError("Use a positive concurrency limit no larger than max_jobs.")
        self._headless = headless
        self._channel = channel
        self._timeout_ms = timeout_ms
        self._filter = filtering or FilterPolicy()
        self._profiles_dir = (
            Path(profiles_dir) if profiles_dir is not None else user_data_path("python-uia")
        )
        self._profile_store: ProfileStore | None = None
        self._sessions: dict[str, Session] = {}
        self._jobs: dict[str, Job] = {}
        self._max_jobs = max_jobs
        self._workers = asyncio.Semaphore(max_concurrency)
        self._management = asyncio.Lock()
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._closing = False

    @property
    def _profiles(self) -> ProfileStore:
        if self._profile_store is None:
            self._profile_store = ProfileStore(self._profiles_dir)
        return self._profile_store

    async def start(self) -> "UIA":
        async with self._management:
            if self._closing:
                raise RuntimeError("This UIA instance has closed.")
            if self._browser is None:
                playwright = await async_playwright().start()
                try:
                    self._browser = await playwright.chromium.launch(
                        headless=self._headless,
                        channel=self._channel,
                        ignore_default_args=["--disable-popup-blocking"],
                    )
                except BaseException:
                    await playwright.stop()
                    raise
                self._playwright = playwright
        return self

    async def __aenter__(self) -> "UIA":
        return await self.start()

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.close()

    @property
    def browser_version(self) -> str:
        if self._browser is None:
            raise RuntimeError("Start UIA before querying the browser version.")
        return self._browser.version

    def create_profile(self, alias: str) -> Profile:
        return self._profiles.create(alias)

    def list_profiles(self) -> tuple[Profile, ...]:
        return self._profiles.list()

    def delete_profile(self, profile_id: str) -> None:
        self._profiles.delete(profile_id)

    async def open_session(self, profile_id: str | None = None) -> Session:
        await self.start()
        async with self._management:
            if self._closing or self._browser is None:
                raise RuntimeError("This UIA instance has closed.")
            lock = self._profiles.lock(profile_id) if profile_id is not None else None
            context = None
            try:
                state = self._profiles.read_state(profile_id) if profile_id is not None else None
                context = await self._browser.new_context(
                    storage_state=state,
                    service_workers="allow" if self._filter.mode == "compatibility" else "block",
                )
                if self._filter.mode != "compatibility":

                    async def filter_request(route: Route) -> None:
                        await self._filter.route(route)

                    await context.route("**/*", filter_request)
                context.set_default_timeout(self._timeout_ms)
                session = Session(context, profile_id, self._timeout_ms, lock)
                self._sessions[session.session_id] = session
                return session
            except BaseException:
                try:
                    if context is not None:
                        await context.close()
                finally:
                    if lock is not None:
                        lock.release()
                raise

    @asynccontextmanager
    async def session(self, profile_id: str | None = None) -> AsyncIterator[Session]:
        session = await self.open_session(profile_id)
        try:
            yield session
        finally:
            await self.close_session(session.session_id)

    def get_session(self, session_id: str) -> Session:
        try:
            return self._sessions[session_id]
        except KeyError as exc:
            raise UIAError(ErrorCode.SESSION_NOT_FOUND, "Session not found.") from exc

    def list_sessions(self) -> tuple[SessionInfo, ...]:
        return tuple(session.info for session in self._sessions.values())

    async def save_session(self, session_id: str) -> None:
        session = self.get_session(session_id)
        if session.profile_id is None:
            raise UIAError(
                ErrorCode.STATE_UNAVAILABLE, "Only named profiles can save browser state."
            )
        async with session._operation:
            if session._closed:
                raise UIAError(ErrorCode.SESSION_NOT_FOUND, "This session is closed.")
            state = await session._context.storage_state(indexed_db=True)
            self._profiles.save_state(session.profile_id, state)

    async def close_session(self, session_id: str) -> None:
        async with self._management:
            session = self._sessions.pop(session_id, None)
            if session is not None:
                await session._close()

    def submit_job(self, profile_id: str, workflow: Workflow) -> Job:
        if self._closing:
            raise RuntimeError("This UIA instance has closed.")
        self._reserve_jobs(1)
        return self._queue_job(profile_id, workflow, None)

    def _reserve_jobs(self, count: int) -> None:
        if sum(not job._task.done() for job in self._jobs.values()) + count > self._max_jobs:
            raise ValueError("The job queue does not have room for this request.")
        for job_id, job in tuple(self._jobs.items()):
            if len(self._jobs) + count <= self._max_jobs:
                break
            if job._task.done():
                del self._jobs[job_id]

    def _queue_job(
        self,
        profile_id: str,
        workflow: Workflow,
        batch_workers: asyncio.Semaphore | None,
    ) -> Job:
        job_id = uuid4().hex
        task = asyncio.create_task(self._run_job(job_id, profile_id, workflow, batch_workers))
        job = Job(job_id, profile_id, task)
        self._jobs[job_id] = job
        return job

    async def _run_job(
        self,
        job_id: str,
        profile_id: str,
        workflow: Workflow,
        batch_workers: asyncio.Semaphore | None,
    ) -> JobResult:
        async def run() -> object:
            async with self._workers, self.session(profile_id) as session:
                return await workflow(session)

        try:
            if batch_workers is None:
                value = await run()
            else:
                async with batch_workers:
                    value = await run()
            return JobResult(job_id=job_id, profile_id=profile_id, status="completed", value=value)
        except asyncio.CancelledError:
            return JobResult(job_id=job_id, profile_id=profile_id, status="cancelled")
        except Exception as exc:
            error_code = exc.code if isinstance(exc, UIAError) else ErrorCode.ACTION_FAILED
            return JobResult(
                job_id=job_id, profile_id=profile_id, status="failed", error_code=error_code
            )

    def get_job(self, job_id: str) -> Job:
        return self._jobs[job_id]

    def cancel_job(self, job_id: str) -> bool:
        return self.get_job(job_id)._task.cancel()

    async def run_many(
        self, profile_ids: Iterable[str], workflow: Workflow, *, max_concurrency: int = 3
    ) -> tuple[JobResult, ...]:
        ids = tuple(profile_ids)
        if max_concurrency < 1 or len(set(ids)) != len(ids):
            raise ValueError("Use a positive concurrency limit and distinct profile IDs.")
        if self._closing:
            raise RuntimeError("This UIA instance has closed.")
        self._reserve_jobs(len(ids))
        workers = asyncio.Semaphore(max_concurrency)
        jobs = [self._queue_job(profile_id, workflow, workers) for profile_id in ids]
        try:
            return tuple(await asyncio.gather(*(job.wait() for job in jobs)))
        except asyncio.CancelledError:
            for job in jobs:
                job._task.cancel()
            await asyncio.gather(*(job._task for job in jobs), return_exceptions=True)
            raise

    async def close(self) -> None:
        async with self._management:
            if self._closing:
                return
            self._closing = True
        jobs = [job._task for job in self._jobs.values() if not job._task.done()]
        for job in jobs:
            job.cancel()
        try:
            await asyncio.gather(*jobs, return_exceptions=True)
            for session_id in tuple(self._sessions):
                with suppress(Error):
                    await self.close_session(session_id)
        finally:
            try:
                if self._browser is not None:
                    await self._browser.close()
            finally:
                if self._playwright is not None:
                    await self._playwright.stop()
                self._playwright = None
                self._browser = None
