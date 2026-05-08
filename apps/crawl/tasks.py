from celery import shared_task


@shared_task
def run_crawl_run(run_id: str):
    raise NotImplementedError("Crawl orchestration is not implemented yet.")


@shared_task
def run_crawl_job(job_id: str):
    raise NotImplementedError("Per-source crawl job is not implemented yet.")
