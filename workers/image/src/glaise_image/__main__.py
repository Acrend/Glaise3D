from glaise_worker import serve

from .worker import ImageWorker

serve(ImageWorker())
