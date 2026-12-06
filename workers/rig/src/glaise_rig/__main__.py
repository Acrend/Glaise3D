from glaise_worker import serve

from .worker import RigWorker

serve(RigWorker())
