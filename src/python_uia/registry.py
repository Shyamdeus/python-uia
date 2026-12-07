from collections import Counter
from contextlib import suppress
from dataclasses import dataclass, field
from importlib.resources import files
from typing import TypedDict, cast
from uuid import uuid4

from playwright.async_api import ElementHandle, Error, Frame, JSHandle, Page

from .models import Bounds, Capability, Element, ErrorCode, Inventory, UIAError

SCANNER = files("python_uia").joinpath("scanner.js").read_text(encoding="utf-8")


class Candidate(TypedDict):
    token: int
    fingerprint: str
    stable: list[str]
    role: str
    name: str
    scope: str | None
    capabilities: list[str]
    bounds: dict[str, float]
    in_viewport: bool
    hit_testable: bool | None
    visually_rendered: bool


@dataclass(frozen=True)
class Entry:
    element: Element
    candidate: Candidate


@dataclass
class FrameState:
    frame: Frame
    handle: JSHandle
    epoch: str = field(default_factory=lambda: uuid4().hex)
    entries: dict[str, Entry] = field(default_factory=dict)

    async def dispose(self) -> None:
        with suppress(Error):
            await self.handle.evaluate("(scanner) => scanner.stop()")
        with suppress(Error):
            await self.handle.dispose()


class Registry:
    def __init__(self, page: Page, page_id: str, session_id: str, profile_id: str | None) -> None:
        self._page = page
        self._page_id = page_id
        self._session_id = session_id
        self._profile_id = profile_id
        self._frames: dict[Frame, FrameState] = {}
        self._frame_ids: dict[Frame, str] = {}
        self._retired: list[FrameState] = []
        self._navigations: dict[Frame, int] = {}
        self._sequence = 0
        self.inventory = Inventory(page_id=page_id, session_id=session_id, revision=0, elements=())
        page.on("framenavigated", self._invalidate)
        page.on("framedetached", self._detach)

    def _invalidate(self, frame: Frame) -> None:
        self._sequence += 1
        self._navigations[frame] = self._sequence
        state = self._frames.pop(frame, None)
        if state:
            self._retired.append(state)

    def _detach(self, frame: Frame) -> None:
        self._invalidate(frame)
        self._frame_ids.pop(frame, None)
        self._navigations.pop(frame, None)

    async def close(self) -> None:
        self._page.remove_listener("framenavigated", self._invalidate)
        self._page.remove_listener("framedetached", self._detach)
        states = [*self._frames.values(), *self._retired]
        self._frames.clear()
        self._frame_ids.clear()
        self._navigations.clear()
        self._retired.clear()
        for state in states:
            await state.dispose()

    async def _scan_frame(self, frame: Frame, fresh: bool) -> FrameState:
        generation = self._navigations.get(frame, 0)
        state = self._frames.get(frame)
        if state is None:
            handle = await frame.evaluate_handle(SCANNER)
            state = FrameState(frame, handle)
            if frame.is_detached() or generation != self._navigations.get(frame, 0):
                await state.dispose()
                raise UIAError(ErrorCode.SCAN_FAILED, "The frame changed during discovery.")
            self._frames[frame] = state

        rows = cast(
            list[Candidate] | None,
            await state.handle.evaluate("(scanner, fresh) => scanner.scan(fresh)", fresh),
        )
        if self._frames.get(frame) is not state:
            raise UIAError(ErrorCode.SCAN_FAILED, "The frame changed during discovery.")
        if rows is not None:
            self._reconcile(state, rows)
        return state

    def _reconcile(self, state: FrameState, rows: list[Candidate]) -> None:
        previous = tuple(state.entries.values())
        previous_by_node = {
            (entry.candidate["token"], entry.candidate["fingerprint"]): entry for entry in previous
        }
        old_anchors = Counter(key for entry in previous for key in entry.candidate["stable"])
        new_anchors = Counter(key for row in rows for key in row["stable"])
        anchored = {
            (key, entry.candidate["fingerprint"]): entry
            for entry in previous
            for key in entry.candidate["stable"]
            if old_anchors[key] == new_anchors[key] == 1
        }
        exact = [previous_by_node.get((row["token"], row["fingerprint"])) for row in rows]
        used = {entry.element.uia_id for entry in exact if entry is not None}
        proposals: list[dict[str, Entry]] = []
        for row, entry in zip(rows, exact, strict=True):
            matching: dict[str, Entry] = {}
            if entry is None:
                for key in row["stable"]:
                    prior = anchored.get((key, row["fingerprint"]))
                    if prior and prior.element.uia_id not in used:
                        matching[prior.element.uia_id] = prior
            proposals.append(matching)
        proposed = Counter(uia_id for matching in proposals for uia_id in matching)

        frame_id = self._frame_ids.setdefault(state.frame, uuid4().hex)
        entries: dict[str, Entry] = {}
        for row, entry, matching in zip(rows, exact, proposals, strict=True):
            if entry is None and len(matching) == 1:
                candidate_id, prior = next(iter(matching.items()))
                if proposed[candidate_id] == 1:
                    entry = prior

            element = Element(
                uia_id=entry.element.uia_id if entry else uuid4().hex,
                session_id=self._session_id,
                profile_id=self._profile_id,
                page_id=self._page_id,
                frame_id=frame_id,
                document_epoch=state.epoch,
                role=row["role"],
                name=row["name"],
                scope=row["scope"],
                capabilities=tuple(Capability(capability) for capability in row["capabilities"]),
                bounds=Bounds.model_validate(row["bounds"]),
                in_viewport=row["in_viewport"],
                hit_testable=row["hit_testable"],
                visually_rendered=row["visually_rendered"],
            )
            entries[element.uia_id] = Entry(element, row)
        state.entries = entries

    async def scan(self, fresh: bool) -> Inventory:
        retired, self._retired = self._retired, []
        for state in retired:
            await state.dispose()
        states = []
        skipped = 0
        for frame in self._page.frames:
            try:
                states.append(await self._scan_frame(frame, fresh))
            except (Error, UIAError) as exc:
                if frame == self._page.main_frame:
                    raise UIAError(
                        ErrorCode.SCAN_FAILED, "Could not scan the main document."
                    ) from exc
                skipped += 1

        current: list[Element] = []
        for state in states:
            if self._frames.get(state.frame) is state:
                current.extend(entry.element for entry in state.entries.values())
            elif state.frame == self._page.main_frame:
                raise UIAError(ErrorCode.SCAN_FAILED, "The main document changed during discovery.")
            else:
                skipped += 1
        elements = tuple(current)
        if elements != self.inventory.elements or skipped != self.inventory.skipped_frames:
            self.inventory = Inventory(
                page_id=self._page_id,
                session_id=self._session_id,
                revision=self.inventory.revision + 1,
                elements=elements,
                skipped_frames=skipped,
            )
        return self.inventory

    async def resolve(self, uia_id: str) -> tuple[Element, ElementHandle]:
        for state in self._frames.values():
            previous = state.entries.get(uia_id)
            if previous is not None:
                break
        else:
            raise UIAError(
                ErrorCode.STALE_ELEMENT, "Scan this page for a current element reference."
            )

        try:
            await self._scan_frame(state.frame, True)
            refreshed = state.entries.get(uia_id)
            if self._frames.get(state.frame) is state and refreshed:
                candidate = refreshed.candidate
                handle = await state.handle.evaluate_handle(
                    "(scanner, candidate) => scanner.target(candidate)",
                    {"token": candidate["token"], "fingerprint": candidate["fingerprint"]},
                )
                target = handle.as_element()
                if target is not None and self._frames.get(state.frame) is state:
                    return refreshed.element, target
                await handle.dispose()
            if self._frames.get(state.frame) is state and not refreshed:
                anchors = Counter(
                    key for entry in state.entries.values() for key in entry.candidate["stable"]
                )
                if any(anchors[key] > 1 for key in previous.candidate["stable"]):
                    raise UIAError(
                        ErrorCode.AMBIGUOUS_ELEMENT, "Several controls match this reference."
                    )
        except Error as exc:
            raise UIAError(ErrorCode.STALE_ELEMENT, "The target document changed.") from exc
        raise UIAError(ErrorCode.STALE_ELEMENT, "The target changed or is no longer actionable.")
