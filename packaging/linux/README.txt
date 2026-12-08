Glaise3D for Linux: the control plane, the interface and the demo
=================================================================

This archive runs the Glaise3D demo without Docker: the real control plane and interface, with
simulated workers that fake their results. No GPU and no model download are needed.

    ./glaise-demo          then open http://127.0.0.1:7900

The binaries are static: they run on any Linux distribution of the archive's architecture.

What it holds:

    glaise-demo                 starts the demo: `bin/glaise serve --launch demo`, with its
                                library in ~/.local/share/glaise3d-demo
    bin/glaise                  the control plane: API, job queue, interface
    bin/glaise-mock-worker      the simulated worker; the control plane starts six of them,
                                starts one again when it stops and keeps their logs in the
                                `logs` folder of the library
    share/ui/                   the interface
    LICENSE, NOTICE             Apache-2.0

The real workers (image, 3D model, review, rig, animation, assembly) are not in this archive yet:
they run as container images with an NVIDIA GPU. `bin/glaise serve --help` shows how to point the
control plane at workers that run elsewhere. A package that installs them too is on the roadmap:
https://acrend.github.io/Glaise3D/guide/roadmap/

Guide: https://acrend.github.io/Glaise3D/guide/installing/
