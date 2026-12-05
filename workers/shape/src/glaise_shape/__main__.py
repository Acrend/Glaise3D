from glaise_worker import serve

from .worker import ShapeWorker

serve(ShapeWorker())
