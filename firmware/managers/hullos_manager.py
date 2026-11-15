from managers.base_manager import CLBDeviceManager
import sys
import os
import random
from HullOS.engine import Engine
from HullOS.script_parser import parse, ParseError
from HullOS.script_context import ScriptContext


class _ScriptHandle:
    """
    Lightweight object that exposes a manager's script functions as attributes,
    enabling dotted access from within scripts:  pixel.fill(255, 0, 0)
    """
    def __init__(self, funcs):
        self._funcs = funcs

    def __getattr__(self, name):
        try:
            return self._funcs[name]
        except KeyError:
            raise AttributeError(f"No script function '{name}'")

    def __repr__(self):
        return f"<ScriptHandle [{', '.join(self._funcs)}]>"


class Manager(CLBDeviceManager):
    version = "3.0.0"

    device_default_settings = {
        "default_program": "default.pyish",
        "program_folder":  "/HullOS/code",
        "run_on_power_up": True,
    }

    def __init__(self, clb):
        super().__init__(clb)
        self.engine    = Engine(clb)
        self.first_run = True

    def setup(self, settings):
        super().setup(settings)
        if not self.enabled:
            self.state = self.STATE_DISABLED

    def setup_services(self):
        pass   # namespace built on demand when a task starts

    # ------------------------------------------------------------------
    # Script namespace construction
    # ------------------------------------------------------------------

    def _build_context(self):
        """
        Build a ScriptContext whose namespace contains:

        Unqualified names (last manager to define a name wins):
          - Every command from every enabled manager's get_interface()
          - Extra callables from get_script_functions() (quiet sensor reads etc.)

        Qualified handles — one per manager, accessed as  mgr_name.command():
          - pixel.fill(r, g, b)
          - stepper.move(mm)
          - hcsr04.reading()

        Blocking commands (declared via get_script_wait_conditions) are wrapped
        so that wait=True (the default) causes the task to pause until the
        hardware operation completes.  Pass wait=False to fire-and-forget.
        """
        ctx = ScriptContext()

        ns = {
            '__builtins__': {},
            'True':   True,
            'False':  False,
            'None':   None,
            'print':  print,
            'abs':    abs,
            'min':    min,
            'max':    max,
            'int':    int,
            'float':  float,
            'str':    str,
            'bool':   bool,
            'range':  range,
            'random': random.randint,
        }

        for _name, mgr in self.clb.manager_entries:
            if not mgr.enabled:
                continue

            wait_conds = {}
            if hasattr(mgr, 'get_script_wait_conditions'):
                wait_conds = mgr.get_script_wait_conditions()

            mgr_funcs = {}

            for cmd_name, entry in mgr.get_interface().items():
                handler  = entry[1]
                wait_fn  = wait_conds.get(cmd_name)
                wrapped  = self._wrap(ctx, handler, wait_fn)
                ns[cmd_name]          = wrapped   # unqualified (last manager wins)
                mgr_funcs[cmd_name]   = wrapped   # for the manager handle

            if hasattr(mgr, 'get_script_functions'):
                for fn_name, fn in mgr.get_script_functions().items():
                    ns[fn_name]        = fn
                    mgr_funcs[fn_name] = fn

            # Add manager handle for qualified access: pixel.fill(...) etc.
            if mgr_funcs:
                ns[mgr.name] = _ScriptHandle(mgr_funcs)

        ctx.namespace = ns
        return ctx

    def _wrap(self, ctx, handler, wait_fn):
        """
        Return a script-callable wrapper for a manager command handler.
        Non-blocking commands are returned unwrapped.
        Blocking commands accept an optional 'wait' keyword (default True):
          move(300)           — blocks until motors stop
          move(300, wait=False) — fire-and-forget
        """
        if wait_fn is None:
            return handler

        def wrapped(*args, wait=True, **kwargs):
            handler(*args, **kwargs)
            if wait:
                ctx.set_wait(wait_fn)

        return wrapped

    # ------------------------------------------------------------------
    # CLB manager lifecycle
    # ------------------------------------------------------------------

    def update(self):
        if self.unresolved_dependencies():
            if self.state != self.STATE_WAITING:
                self.state = self.STATE_WAITING
                self.set_status(5002, "HullOS paused (waiting for dependencies)")
            return

        if self.state != self.STATE_OK:
            self.state = self.STATE_OK
            self.set_status(5001, "HullOS OK")
            if self.first_run:
                self.first_run = False
                if self.settings.get("run_on_power_up", True):
                    prog = self.settings.get("default_program", "")
                    if prog:
                        self.command_start_task("boot", prog)

        self.engine.update()

    def teardown(self):
        self.set_status(5012, "HullOS manager torn down")

    def get_interface(self):
        return {
            "start": ("Start a script task: start(name, file)", self.command_start_task),
            "stop":  ("Stop a running task: stop(name)",        self.command_stop_task),
            "tasks": ("List tasks and their states",            self.command_list_tasks),
        }

    # ------------------------------------------------------------------
    # Commands
    # ------------------------------------------------------------------

    def command_start_task(self, task_name="main", program_name=""):
        if not program_name:
            program_name = self.settings.get("default_program", "")
        if not program_name:
            print("[HullOS] No program name supplied")
            return

        folder = self.settings.get("program_folder", "/HullOS/code")
        try:
            os.stat(folder)
        except OSError:
            print(f"[HullOS] Creating program folder: {folder}")
            os.mkdir(folder)

        path = folder + '/' + program_name
        try:
            with open(path, "r") as f:
                source = f.read()
        except OSError:
            print(f"[HullOS] Program not found: {path}")
            return

        try:
            nodes = parse(source)
        except ParseError as e:
            print(f"[HullOS] Parse error in {program_name}: {e}")
            return

        ctx = self._build_context()
        self.engine.start_task(task_name, nodes, ctx)
        print(f"[HullOS] Started '{task_name}' from {program_name} ({len(nodes)} nodes)")

    def command_stop_task(self, task_name="main"):
        self.engine.stop_task(task_name)
        print(f"[HullOS] Stopped '{task_name}'")

    def command_list_tasks(self):
        if not self.engine.tasks:
            print("[HullOS] No tasks")
            return
        for name, task in self.engine.tasks.items():
            suffix = f" ({task.error_msg})" if task.state == task.STATE_ERROR else ""
            print(f"  {name}: {task.state}{suffix}")
