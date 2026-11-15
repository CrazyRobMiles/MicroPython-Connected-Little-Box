version = "1.0.0"


class ScriptContext:
    """
    Holds the execution namespace and any pending hardware-wait condition
    for a running script task.

    pending_wait
    ------------
    Set by a script function that starts a blocking hardware operation
    (e.g. move, rotate).  It must be a callable that returns True when
    the operation has finished and execution can resume.

    The task executor sets pending_wait to None and transitions to
    STATE_WAITING immediately after an exec node that causes it to be set.
    On every subsequent engine tick the executor calls pending_wait(); when
    it returns True the wait is cleared and execution continues.
    """

    def __init__(self):
        self.namespace    = {}
        self.pending_wait = None

    def set_wait(self, condition_fn):
        self.pending_wait = condition_fn
