from glaise_worker import serve

from .worker import JudgeWorker

serve(JudgeWorker())
