from glaise_worker import serve

from .worker import AssemblyWorker

serve(AssemblyWorker())
