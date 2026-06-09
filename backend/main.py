from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from . import llm, store
from .models import (
    AnnualTurn,
    Choice,
    ChoiceSubmit,
    CustomChoiceCommit,
    CustomChoicePreview,
    CustomChoiceRequest,
    Life,
    LifeCreate,
    LifeReport,
    LifeSnapshot,
    TimelineResponse,
)
from .state import advance_life, build_report, create_life, generate_turn

app = FastAPI(title="AltLife API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def startup() -> None:
    store.init_db()


def load_life_or_404(life_id: str) -> Life:
    data = store.get_life(life_id)
    if not data:
        raise HTTPException(status_code=404, detail="Life not found")
    return Life.model_validate(data)


def load_turns(life_id: str) -> list[AnnualTurn]:
    return [AnnualTurn.model_validate(item) for item in store.list_turns(life_id)]


def stream_event(kind: str, payload: object) -> str:
    return json.dumps({"type": kind, "payload": payload}, ensure_ascii=False) + "\n"


async def stream_snapshot(producer) -> AsyncIterator[str]:
    queue: asyncio.Queue[tuple[str, object] | None] = asyncio.Queue()

    def on_chunk(text: str) -> None:
        queue.put_nowait(("chunk", text))

    async def run() -> None:
        try:
            result = await producer(on_chunk)
            await queue.put(("final", result.model_dump()))
        except Exception as exc:
            await queue.put(("error", str(exc)))
        finally:
            await queue.put(None)

    task = asyncio.create_task(run())
    yield stream_event("status", "正在整理人生档案...")
    try:
        while True:
            item = await queue.get()
            if item is None:
                break
            kind, payload = item
            yield stream_event(kind, payload)
    finally:
        await task


def streaming_response(producer) -> StreamingResponse:
    return StreamingResponse(stream_snapshot(producer), media_type="application/x-ndjson")


async def create_snapshot(profile: LifeCreate, on_chunk=None) -> LifeSnapshot:
    life = create_life(profile)
    turn = await generate_turn(life, [], on_chunk=on_chunk)
    store.save_life(life.model_dump())
    store.save_turn(turn.model_dump())
    return LifeSnapshot(life=life, current_turn=turn)


async def submit_choice_snapshot(life_id: str, body: ChoiceSubmit, on_chunk=None) -> LifeSnapshot:
    life = load_life_or_404(life_id)
    if not life.is_alive:
        raise HTTPException(status_code=409, detail="Life already ended")
    latest_data = store.latest_turn(life_id)
    if not latest_data:
        raise HTTPException(status_code=404, detail="Current turn not found")
    turn = AnnualTurn.model_validate(latest_data)
    selected = next((choice for choice in turn.choices if choice.id == body.choice_id), None)
    if not selected:
        raise HTTPException(status_code=400, detail="Choice not found")
    life, completed_turn = advance_life(life, turn, selected)
    store.save_turn(completed_turn.model_dump())
    if life.is_alive:
        next_turn = await generate_turn(life, [item.model_dump() for item in load_turns(life_id)], on_chunk=on_chunk)
        store.save_turn(next_turn.model_dump())
    else:
        next_turn = completed_turn
        report = build_report(life, load_turns(life_id))
        store.save_report(life_id, report.model_dump())
    store.save_life(life.model_dump())
    return LifeSnapshot(life=life, current_turn=next_turn)


async def commit_custom_choice_snapshot(life_id: str, body: CustomChoiceCommit, on_chunk=None) -> LifeSnapshot:
    life = load_life_or_404(life_id)
    if not life.is_alive:
        raise HTTPException(status_code=409, detail="Life already ended")
    latest_data = store.latest_turn(life_id)
    if not latest_data:
        raise HTTPException(status_code=404, detail="Current turn not found")
    turn = AnnualTurn.model_validate(latest_data)
    custom = Choice.model_validate(body.choice.model_dump() | {"id": "CUSTOM"})
    turn.choices.append(custom)
    life, completed_turn = advance_life(life, turn, custom)
    store.save_turn(completed_turn.model_dump())
    if life.is_alive:
        next_turn = await generate_turn(life, [item.model_dump() for item in load_turns(life_id)], on_chunk=on_chunk)
        store.save_turn(next_turn.model_dump())
    else:
        next_turn = completed_turn
        report = build_report(life, load_turns(life_id))
        store.save_report(life_id, report.model_dump())
    store.save_life(life.model_dump())
    return LifeSnapshot(life=life, current_turn=next_turn)


@app.post("/api/lives", response_model=LifeSnapshot)
async def create(profile: LifeCreate) -> LifeSnapshot:
    return await create_snapshot(profile)


@app.post("/api/lives/stream")
async def create_stream(profile: LifeCreate) -> StreamingResponse:
    return streaming_response(lambda on_chunk: create_snapshot(profile, on_chunk=on_chunk))


@app.get("/api/lives/{life_id}", response_model=LifeSnapshot)
def get_life(life_id: str) -> LifeSnapshot:
    life = load_life_or_404(life_id)
    latest = store.latest_turn(life_id)
    return LifeSnapshot(life=life, current_turn=AnnualTurn.model_validate(latest) if latest else None)


@app.post("/api/lives/{life_id}/choices", response_model=LifeSnapshot)
async def submit_choice(life_id: str, body: ChoiceSubmit) -> LifeSnapshot:
    return await submit_choice_snapshot(life_id, body)


@app.post("/api/lives/{life_id}/choices/stream")
async def submit_choice_stream(life_id: str, body: ChoiceSubmit) -> StreamingResponse:
    return streaming_response(lambda on_chunk: submit_choice_snapshot(life_id, body, on_chunk=on_chunk))


@app.post("/api/lives/{life_id}/custom-choice", response_model=CustomChoicePreview)
async def custom_choice(life_id: str, body: CustomChoiceRequest) -> CustomChoicePreview:
    life = load_life_or_404(life_id)
    result = await llm.parse_custom_choice(life, body.text)
    return CustomChoicePreview.model_validate(result)


@app.post("/api/lives/{life_id}/custom-choice/commit", response_model=LifeSnapshot)
async def commit_custom_choice(life_id: str, body: CustomChoiceCommit) -> LifeSnapshot:
    return await commit_custom_choice_snapshot(life_id, body)


@app.post("/api/lives/{life_id}/custom-choice/commit/stream")
async def commit_custom_choice_stream(life_id: str, body: CustomChoiceCommit) -> StreamingResponse:
    return streaming_response(lambda on_chunk: commit_custom_choice_snapshot(life_id, body, on_chunk=on_chunk))


@app.get("/api/lives/{life_id}/timeline", response_model=TimelineResponse)
def timeline(life_id: str) -> TimelineResponse:
    life = load_life_or_404(life_id)
    turns = load_turns(life_id)
    branches = [branch for turn in turns for branch in turn.collapsed_branches]
    return TimelineResponse(life=life, turns=turns, collapsed_branches=branches)


@app.get("/api/lives/{life_id}/report", response_model=LifeReport)
def report(life_id: str) -> LifeReport:
    life = load_life_or_404(life_id)
    existing = store.get_report(life_id)
    if existing:
        return LifeReport.model_validate(existing)
    if life.is_alive:
        raise HTTPException(status_code=409, detail="Life is still alive")
    result = build_report(life, load_turns(life_id))
    store.save_report(life_id, result.model_dump())
    return result
