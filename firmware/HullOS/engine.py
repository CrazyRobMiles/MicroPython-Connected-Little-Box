version = "3.0.0"

from HullOS.task import Task


class Engine:

    def __init__(self, clb):
        self.clb   = clb
        self.tasks = {}

    def start_task(self, task_id, nodes, ctx, output=print):
        if task_id not in self.tasks:
            self.tasks[task_id] = Task(self.clb)
        self.tasks[task_id].start(nodes, ctx, output)

    def stop_task(self, task_id):
        if task_id in self.tasks:
            self.tasks[task_id].stop()

    def update(self):
        for task in self.tasks.values():
            task.update()

    def active_tasks(self):
        return any(t.is_running() for t in self.tasks.values())
