"""Run a Python script after seeding the random generators. Runs in the tool's environment.

    python seeded.py <seed> <script.py> [arguments of the script...]

SkinTokens draws a rig by sampling and its command line takes no seed: without this, the same
model gives another rig at every run and a result cannot be made again.
"""

import os
import random
import runpy
import sys

import numpy
import torch

seed, script = int(sys.argv[1]), sys.argv[2]
random.seed(seed)
numpy.random.seed(seed % 2**32)
torch.manual_seed(seed)

sys.argv = sys.argv[2:]
# As `python <script>` would: the script finds the modules that lie beside it.
sys.path[0] = os.path.dirname(os.path.abspath(script))
runpy.run_path(script, run_name="__main__")
