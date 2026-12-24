from celery import Celery, shared_task

celery_app = Celery("shop")


@celery_app.task(name="emails.send")
def send_email(to):
    """Send the welcome email."""
    return to


@shared_task
def cleanup():
    return None
