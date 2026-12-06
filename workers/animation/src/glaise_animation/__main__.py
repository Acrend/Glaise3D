from glaise_worker import serve

from .worker import AnimationWorker

serve(AnimationWorker())
