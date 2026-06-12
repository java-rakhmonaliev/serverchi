"""Background job execution.

Beta: a thread pool inside the API process. The interface (submit_deploy) is
deliberately tiny so this can be swapped for Celery + Redis without touching
the API or the pipeline.
"""

from concurrent.futures import ThreadPoolExecutor

from serverchi.engine.pipeline import run_deploy

_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="serverchi-deploy")


def submit_deploy(app_id: int, deployment_id: int) -> None:
    _executor.submit(run_deploy, app_id, deployment_id)
