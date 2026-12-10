Glaise3D for Linux: the control plane, the interface, the demo and the real workers
===================================================================================

This archive runs Glaise3D without Docker. The demo has simulated workers that fake their
results: no GPU and no model download are needed.

    ./glaise-demo          then open http://127.0.0.1:7900

The studio runs the real workers on an NVIDIA graphics card (driver 570 or newer). Each worker
needs its engine (Python, PyTorch, the CUDA libraries: several gigabytes), installed once from
the Models window, then its models, downloaded from the same window.

    ./glaise-studio        then open http://127.0.0.1:7900

The binaries are static: they run on any Linux distribution of the archive's architecture.

What it holds:

    glaise-demo                 starts the demo: `bin/glaise serve --launch demo`, with its
                                library in ~/.local/share/glaise3d-demo
    glaise-studio               starts the real workers: `bin/glaise serve --launch local`,
                                with its library, engines and models in ~/.local/share/glaise3d
    bin/glaise                  the control plane: API, job queue, interface
    bin/glaise-mock-worker      the simulated worker; the control plane starts six of them,
                                starts one again when it stops and keeps their logs in the
                                `logs` folder of the library
    bin/uv                      uv, which installs the engines of the real workers
    share/ui/                   the interface
    share/glaise3d/workers/     the code of the real workers and the locks of their engines
    LICENSE, NOTICE             Apache-2.0

The engines are installed into the library, beside nothing else on the system: deleting one from
the Models window gives its space back. The real workers also need a C compiler (gcc) and the
OpenGL libraries of a desktop. `bin/glaise serve --help` shows how to point the control plane at
workers that run elsewhere, such as the container images.

Guide: https://acrend.github.io/Glaise3D/guide/installing/
