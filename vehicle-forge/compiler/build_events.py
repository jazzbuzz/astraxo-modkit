"""Compiler stage notifications and console-free native tool execution."""
import subprocess
import sys

on_stage = None


def stage(name):
    if on_stage is not None:
        on_stage(name)


def run_tool(args, **options):
    options.setdefault("creationflags", getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if on_stage is not None:
        options.setdefault("stdout", sys.stdout)
        options.setdefault("stderr", sys.stderr)
        options.setdefault("stdin", subprocess.DEVNULL)
    return subprocess.run(args, **options)


_pool = None


def start_tool(args, **options):
    """run_tool in the background, at most 8 at once, and its future. Each converter is a single core that waits for its disk: one after the other a car
    waited 9 to 10 s for some 53 of them. A cancelled build ends them all the same way, by the job object of the worker (build_worker.contain_children)."""
    global _pool
    if _pool is None:
        from concurrent.futures import ThreadPoolExecutor
        _pool = ThreadPoolExecutor(8, thread_name_prefix="tool")
    return _pool.submit(run_tool, args, **options)
