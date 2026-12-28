"""The routes for System's About, Logs and Tasks: each one service call (`services.system`), shaped."""

from fastapi import APIRouter, Request

from arrt.http.models import AboutOut, LogLineOut, LogsOut, TaskOut, TasksOut
from arrt.http.routes.common import API_PREFIX, services_of
from arrt.http.routes.shapes import instant_out
from arrt.services.system import About, LogsReading
from arrt.services.tasks import TaskReading

router = APIRouter(prefix=API_PREFIX)


@router.get("/system/about")
def get_about(request: Request) -> AboutOut:
    """The server's version, build, uptime and what it serves."""
    return about_out(services_of(request).system.about())


@router.get("/system/logs")
def get_logs(request: Request, level: str | None = None, limit: int | None = None) -> LogsOut:
    """The newest lines since this server started, at `level` or above, at most `limit`; a bad value refuses by name."""
    return logs_out(services_of(request).system.logs(level=level, limit=limit))


@router.get("/system/tasks")
def get_tasks(request: Request) -> TasksOut:
    """Each background job's last pass and its next."""
    return TasksOut(tasks=[task_out(reading) for reading in services_of(request).system.tasks()])


def about_out(about: About) -> AboutOut:
    return AboutOut(
        version=about.version,
        commit=about.commit,
        started_at=about.started_at.isoformat(),
        uptime_seconds=about.uptime_seconds,
        python_version=about.python_version,
        manifest_schema=about.manifest_schema,
        plugin_interface=about.plugin_interface,
        art_root=about.art_root,
    )


def logs_out(reading: LogsReading) -> LogsOut:
    return LogsOut(
        lines=[
            LogLineOut(
                time=line.time,
                level=line.level,
                logger=line.logger,
                event=line.event,
                message=line.message,
                fields=dict(line.fields),
            )
            for line in reading.lines
        ],
        level=reading.level,
        limit=reading.limit,
        held=reading.held,
        capacity=reading.capacity,
        unformatted=reading.unformatted,
    )


def task_out(reading: TaskReading) -> TaskOut:
    return TaskOut(
        task=reading.task,
        title=reading.title,
        schedule=reading.schedule,
        interval_seconds=reading.interval_seconds,
        wakes_early=reading.wakes_early,
        running_since=instant_out(reading.running_since),
        last_started_at=instant_out(reading.last_started_at),
        last_ended_at=instant_out(reading.last_ended_at),
        last_seconds=reading.last_seconds,
        last_outcome=None if reading.last_outcome is None else str(reading.last_outcome),
        last_detail=reading.last_detail,
        next_due_at=instant_out(reading.next_due_at),
    )
