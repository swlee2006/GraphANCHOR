"""Single-worker, non-preemptive queue: interactive jobs precede pending expansion."""
from concurrent.futures import Future
from itertools import count
from queue import PriorityQueue
from threading import Lock, Thread


class PriorityWorkPool:
    def __init__(self):
        self.queue=PriorityQueue(); self.sequence=count(); self.closed=False; self.lock=Lock()
        self.worker=Thread(target=self._work,name="graphanchor-priority",daemon=True)
        self.worker.start()

    def submit(self, fn, *args, priority=0, **kwargs):
        with self.lock:
            if self.closed: raise RuntimeError("Queue is closed")
            future=Future()
            self.queue.put((priority,next(self.sequence),(future,fn,args,kwargs)))
            return future

    def _work(self):
        while True:
            _,_,job=self.queue.get()
            if job is None: return
            future,fn,args,kwargs=job
            if future.set_running_or_notify_cancel():
                try: future.set_result(fn(*args,**kwargs))
                except BaseException as exc: future.set_exception(exc)

    def shutdown(self, wait=False, cancel_futures=True):
        with self.lock:
            self.closed=True
            if cancel_futures:
                while not self.queue.empty():
                    _,_,job=self.queue.get_nowait()
                    if job: job[0].cancel()
            self.queue.put((float("inf"),next(self.sequence),None))
        if wait: self.worker.join()


def scope_steps(paper, base):
    """Importance-ranked prefixes; UI display budget is independent of analysis budget."""
    # Up to three main sentences plus nearby paper/background context, not just three total.
    p,b=min(12,paper),min(12,base)
    yield p,b
    while (p,b)!=(paper,base):
        p,b=min(paper,p+6),min(base,b+6)
        yield p,b
