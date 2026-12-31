"""Run the deterministic stages in order; Store owns durable job state."""


class Workflow:
    def __init__(self,store,inspector):
        self.store=store
        self.inspector=inspector

    def invoke(self,state):
        run_id=state.get('run_id') or self.store.create_run(state['requirement_id'])['id']
        self.store.execute_run(run_id,self.inspector)
        return {**state,'run_id':run_id,'report':self.store.export_report(run_id)}


def build_workflow(store,inspector):
    return Workflow(store,inspector)
