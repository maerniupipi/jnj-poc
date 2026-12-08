"""Lifecycle-managed dispatcher for administrator evaluation batches."""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timezone

from fastapi import FastAPI

from xiaoying_quick.bootstrap.jobs import dispatch_job, enqueue_quick_start
from xiaoying_quick.infrastructure.persistence.repositories.chat import SqlAlchemyChatRepository
from xiaoying_quick.infrastructure.persistence.repositories.eval_results import (
    SqlAlchemyEvalResultRepository,
)
from xiaoying_quick.infrastructure.persistence.repositories.runs import SqlAlchemyRunRepository
from xiaoying_quick.infrastructure.persistence.session import session_scope
from xiaoying_quick.modules.chat.service import ChatService
from xiaoying_quick.modules.identity.principal_snapshot import principal_from_snapshot
from xiaoying_quick.modules.runs.contracts import RunStatus
from xiaoying_quick.modules.runs.service import RunService
from xiaoying_quick.shared.ids import new_id

_LOGGER = logging.getLogger(__name__)
_MAX_QUEUED_ITEMS = 256


class AdminEvalBatchRuntime:
    def __init__(self, app: FastAPI) -> None:
        self._app = app
        settings = app.state.settings
        self._poll_seconds = max(float(settings.job_poll_seconds), 0.1)
        self._stop = asyncio.Event()
        self._wake = asyncio.Event()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._task: asyncio.Task[None] | None = None
        self._closed = threading.Event()
        self._lock = threading.Lock()
        self._in_flight: dict[str, Future[None]] = {}
        self._executor = ThreadPoolExecutor(
            max_workers=8,
            thread_name_prefix="admin-eval",
        )

    def wake(self) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        try:
            loop.call_soon_threadsafe(self._wake.set)
        except RuntimeError:
            return

    async def start(self) -> None:
        if self._task is not None:
            return
        self._loop = asyncio.get_running_loop()
        self._task = asyncio.create_task(self._run(), name="admin-eval-batch-runtime")
        self.wake()

    async def stop(self) -> None:
        if self._task is None:
            return
        self._closed.set()
        self._stop.set()
        self.wake()
        await self._task
        self._task = None
        self._loop = None
        self._executor.shutdown(wait=True, cancel_futures=True)

    async def _run(self) -> None:
        while not self._stop.is_set():
            submitted = 0
            try:
                submitted = await asyncio.to_thread(self._dispatch_ready)
            except Exception:
                _LOGGER.exception("admin eval dispatcher cycle failed")
            if submitted:
                continue
            self._wake.clear()
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=self._poll_seconds)
            except TimeoutError:
                pass

    def _dispatch_ready(self) -> int:
        with self._lock:
            available = _MAX_QUEUED_ITEMS - len(self._in_flight)
        if available <= 0:
            return 0
        with session_scope(self._app.state.session_factory) as database:
            repo = SqlAlchemyEvalResultRepository(database)
            batch_ids = repo.list_running_batch_ids()
            running_item_ids = [
                item_id
                for batch_id in batch_ids
                for item_id in repo.list_running_item_ids(batch_id)
            ]
        for item_id in running_item_ids:
            self._recover_running_item(item_id)
        submitted = 0
        for batch_id in batch_ids:
            while submitted < available and self._submit_claimed(batch_id):
                submitted += 1
        return submitted

    def _recover_running_item(self, item_id: str) -> None:
        with self._lock:
            if self._closed.is_set() or item_id in self._in_flight:
                return
            future = self._executor.submit(self._wait_for_item_run, item_id)
            self._in_flight[item_id] = future
            future.add_done_callback(lambda _: self._complete(item_id))

    def _submit_claimed(self, batch_id: str) -> bool:
        with session_scope(self._app.state.session_factory) as database:
            item = SqlAlchemyEvalResultRepository(database).claim_next(
                batch_id,
                worker_id=new_id("evalworker"),
            )
            if item is None:
                return False
            item_id = item.id
        with self._lock:
            if self._closed.is_set() or item_id in self._in_flight:
                return False
            future = self._executor.submit(self._execute_item, item_id)
            self._in_flight[item_id] = future
            future.add_done_callback(lambda _: self._complete(item_id))
        return True

    def _complete(self, item_id: str) -> None:
        with self._lock:
            self._in_flight.pop(item_id, None)
        if not self._closed.is_set():
            self.wake()

    def _execute_item(self, item_id: str) -> None:
        run_id = ""
        try:
            with session_scope(self._app.state.session_factory) as database:
                repo = SqlAlchemyEvalResultRepository(database)
                item = repo.get_item(item_id)
                if item is None or item.status != "running":
                    return
                batch = repo.get_batch_any_owner(item.batch_id)
                if batch is None:
                    raise RuntimeError("eval_batch_owner_unavailable")
                principal = principal_from_snapshot(batch.principal_snapshot)
                context = json.dumps(item.metadata_json, ensure_ascii=False, separators=(",", ":"))
                question = (
                    "【受控评测上下文：以下为模拟提问人身份/职位信息，不代表真实用户】\n"
                    f"{context}\n\n问题：{item.question}"
                )
                chats = ChatService(
                    SqlAlchemyChatRepository(database),
                    lambda: new_id("session"),
                    lambda: new_id("message"),
                )
                chat_session = chats.get_or_create_session(principal, None, item.question)
                runs = RunService(SqlAlchemyRunRepository(database))
                run = runs.create_run(
                    principal=principal,
                    question=question,
                    session_id=chat_session.id,
                    idempotency_key=f"admin-eval:{item.id}:{item.attempt_count}",
                    insight_meta={
                        "chatbot_id": batch.chatbot_id,
                        "eval_metadata": item.metadata_json,
                    },
                ).run
                chats.append_user_message(chat_session, run.id, question)
                job = enqueue_quick_start(
                    app=self._app,
                    database=database,
                    principal=principal,
                    run_id=run.id,
                    session_id=chat_session.id,
                    question=question,
                    use_memory=False,
                )
                runs.append_event(
                    run_id=run.id,
                    event_type="job.enqueued",
                    payload={"job_id": job.id, "kind": job.kind.value},
                )
                repo.attach_run(item.id, run_id=run.id)
                run_id = run.id
                dispatch_job(self._app, job.id)

            self._wait_for_run(item_id, run_id)
        except Exception as exc:
            _LOGGER.warning("admin eval item failed item=%s", item_id, exc_info=True)
            with session_scope(self._app.state.session_factory) as database:
                SqlAlchemyEvalResultRepository(database).fail_unstarted_item(
                    item_id,
                    error=type(exc).__name__,
                    finished_at=datetime.now(timezone.utc),
                )

    def _wait_for_item_run(self, item_id: str) -> None:
        with session_scope(self._app.state.session_factory) as database:
            item = SqlAlchemyEvalResultRepository(database).get_item(item_id)
            if item is None or item.status != "running" or not item.run_id:
                return
            run_id = item.run_id
        self._wait_for_run(item_id, run_id)

    def _wait_for_run(self, item_id: str, run_id: str) -> None:
        while not self._closed.is_set():
            with session_scope(self._app.state.session_factory) as database:
                run_repo = SqlAlchemyRunRepository(database)
                run = run_repo.get(run_id)
                if run is not None and run.status.is_terminal:
                    runs = RunService(run_repo)
                    answer = runs.peek_final_answer(run_id)
                    succeeded = run.status in {RunStatus.COMPLETED, RunStatus.PARTIAL}
                    error = "" if succeeded else run.status.value
                    SqlAlchemyEvalResultRepository(database).finalize_execution(
                        item_id,
                        answer=answer,
                        error=error,
                        finished_at=datetime.now(timezone.utc),
                    )
                    return
            self._closed.wait(self._poll_seconds)


async def start_admin_eval_runtime(app: FastAPI) -> None:
    runtime = AdminEvalBatchRuntime(app)
    app.state.admin_eval_runtime = runtime
    await runtime.start()


async def stop_admin_eval_runtime(app: FastAPI) -> None:
    runtime = getattr(app.state, "admin_eval_runtime", None)
    if isinstance(runtime, AdminEvalBatchRuntime):
        await runtime.stop()
