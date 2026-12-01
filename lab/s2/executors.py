"""Section 2 · ways to run N tasks.  YOU EDIT THIS FILE.

Every runner takes the same arguments and returns the list of results in task order:
    run_xxx(fn, tasks, n) -> list
where `tasks` is a list of tuples of ints and `fn(*task)` does one unit of work.

Status:
    run_sequential   given
    run_threads      given
    run_processes    given, but it does NOT work yet on Windows/macOS (or with spawn). Find out why.
    run_async        TODO (IO work only: use the async variant of W3)
"""
from __future__ import annotations

import asyncio
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor


def run_sequential(fn, tasks, n=1):
    return [fn(*t) for t in tasks]


def run_threads(fn, tasks, n):
    with ThreadPoolExecutor(max_workers=n) as ex:
        return list(ex.map(lambda t: fn(*t), tasks))


def _execute_task(fn, task):
    return fn(*task)


def run_processes(fn, tasks, n):
    from itertools import repeat

    with ProcessPoolExecutor(max_workers=n) as ex:
        return list(ex.map(_execute_task, repeat(fn), tasks))


async def run_async(afn, tasks, n):
    """Run coroutines with at most n in flight, preserving task order."""

    semaphore = asyncio.Semaphore(n)

    async def execute(task):
        async with semaphore:
            return await afn(*task)

    return await asyncio.gather(
        *(execute(task) for task in tasks)
    )


RUNNERS = {"sequential": run_sequential, "threads": run_threads, "processes": run_processes}
