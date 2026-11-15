version = "3.0.0"

from HullOS.script_parser import EXEC, EVAL_JF, JUMP, STOP


class Task:
    """
    Executes a parsed PythonIsh script one node per engine tick.

    Blocking hardware calls (move, rotate, …) set ctx.pending_wait to a
    condition callable.  The task transitions to STATE_WAITING and advances
    no further until the condition returns True, at which point it resumes
    from the next node.  The condition is first checked on the tick *after*
    it is set, giving the hardware time to start before we poll it.
    """

    STATE_RUNNING  = "running"
    STATE_WAITING  = "waiting"
    STATE_PAUSED   = "paused"
    STATE_FINISHED = "finished"
    STATE_ERROR    = "error"

    def __init__(self, clb):
        self.clb       = clb
        self.state     = self.STATE_FINISHED
        self.nodes     = []
        self.ctx       = None
        self.pc        = 0
        self.error_msg = ""
        self.output    = print

    def start(self, nodes, ctx, output=print):
        self.nodes     = nodes
        self.ctx       = ctx
        self.output    = output
        self.pc        = 0
        self.error_msg = ""
        self.ctx.pending_wait = None
        self.state     = self.STATE_RUNNING

    def stop(self):
        self.state = self.STATE_FINISHED

    def is_running(self):
        return self.state in (self.STATE_RUNNING, self.STATE_WAITING)

    def update(self):

        # --- waiting for hardware to finish --------------------------------
        if self.state == self.STATE_WAITING:
            if self.ctx.pending_wait and self.ctx.pending_wait():
                self.ctx.pending_wait = None
                self.state = self.STATE_RUNNING
            return

        if self.state != self.STATE_RUNNING:
            return

        if self.pc >= len(self.nodes):
            self.state = self.STATE_FINISHED
            return

        node  = self.nodes[self.pc]
        ntype = node[0]

        try:
            if ntype == EXEC:
                exec(node[1], self.ctx.namespace)
                self.pc += 1

            elif ntype == EVAL_JF:
                if eval(node[1], self.ctx.namespace):
                    self.pc += 1
                else:
                    self.pc = node[2]

            elif ntype == JUMP:
                self.pc = node[1]

            elif ntype == STOP:
                self.state = self.STATE_FINISHED
                return

        except Exception as e:
            if ntype == EXEC:
                line_no = node[2]
                code    = node[1]
            elif ntype == EVAL_JF:
                line_no = node[3]
                code    = node[1]
            else:
                line_no = '?'
                code    = ''
            self.error_msg = f"line {line_no} '{code}': {e}"
            self.output(f"[script] Error at {self.error_msg}")
            self.state = self.STATE_ERROR
            return

        # If an exec node triggered a hardware wait, park here until done.
        # Checked on the NEXT tick so hardware has time to start.
        if self.ctx.pending_wait is not None:
            self.state = self.STATE_WAITING
