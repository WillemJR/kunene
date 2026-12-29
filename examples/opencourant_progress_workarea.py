"""
Following one OpenCourant run in a WorkArea, from its status.json.

This is the single-run counterpart of opencourant_progress.py: the same graph
(solve, then read the results out of the VTK files), but run once in a
WorkArea instead of once per design point in a SimulationIterator.

A WorkArea has no progress bars of its own -- those belong to a parallel
study, where a bar per running job is what a terminal can usefully show.
What a WorkArea does have is the same status.json: the graph writes it into
the work directory as it goes, with a state per action and the solver's
percent-complete while it runs. Anything can read it at any time, which is
how a GUI follows a run.

So this example runs the graph in a background thread and follows it from
the main thread with progress.StatusWatcher, printing one line:

    rad 1 of 3: time 12.9 of 40 (97%)   [######----------]  32%

The number in brackets is the action's own progress, the percentage at the
end the whole graph's -- three actions here, so the solver finishing leaves
the run at 33%.

Requirements:
  * OpenCourant on the path ('courant_starter' / 'courant_engine').
    No tqdm needed: the line below is plain print().

Run it from the project root. The run directory is OpenCourant_Progress_WA/,
which a WorkArea empties at the start of every run; cleanup=True removes
the VTK files afterwards, once the readers have had them.
"""

import logging
logging.basicConfig(level=logging.WARNING)

import shutil
import sys
import threading
import time
from pathlib import Path

# Run against the kunene this example ships with, not another copy that
# happens to be installed in the environment.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np

from kunene.args import STATUS_PATH
from kunene.graph_actions import WorkFlow, WorkArea
from kunene.progress import StatusWatcher, job_fraction
from kunene.opencourant_actions import OpenCourantAnalysis
from kunene.vtk_actions import VTK_MetaData, VTK_NodalFieldData

STARTER_DECK = Path('models/cube_TYPE7_0000.rad')
ENGINE_DECK  = Path('models/cube_TYPE7_0001.rad')

STARTER_CMD = 'courant_starter'
ENGINE_CMD  = 'courant_engine'

# The impacting part of the cube model, whose nodes are the ones still
# moving at the end of the run.
PART_ID = 4

POLL_SECONDS = 0.5


def check_prerequisites():
    """Say what is missing rather than fail inside the solver action."""
    ok = True

    for deck in (STARTER_DECK, ENGINE_DECK):
        if not deck.exists():
            print(f"Error: {deck} not found. Run this from the project root.")
            ok = False

    for cmd in (STARTER_CMD, ENGINE_CMD):
        if shutil.which(cmd) is None:
            print(f"Error: '{cmd}' is not on the path. This example needs "
                  f"OpenCourant installed.")
            ok = False

    return ok


def make_work_area():
    """The graph, in a work area of its own: solve, then read the results."""
    wf = WorkFlow('OpenCourant_Progress_WA')

    # create_vtk has the anim_to_vtk converter turn the animation files
    # into the VTK files the two readers below take their data from.
    wf.add_action(OpenCourantAnalysis(name='rad',
                                      starter_cmd=STARTER_CMD,
                                      starter_input_path=STARTER_DECK,
                                      engine_cmd=ENGINE_CMD,
                                      engine_input_path=ENGINE_DECK,
                                      create_vtk=True))

    wf.add_action(VTK_MetaData('mesh', state=-1, required_part_id=PART_ID))
    wf.add_action(VTK_NodalFieldData('nodal', state=-1,
                                     required_part_id=PART_ID,
                                     node_quantities=['NODE_ID', 'Velocity']))

    return WorkArea(wf,
                    copy_paths=[STARTER_DECK, ENGINE_DECK],
                    cleanup=True)          # the VTK files, once they are read


def show(fraction, message):
    """One line of progress, rewritten in place."""
    if message is None:                 # nothing running: before, or after
        message = 'done' if fraction else 'starting'
    width = 20
    filled = int(round((fraction or 0.0) * width))
    bar = '#' * filled + '-' * (width - filled)
    text = f"  {message:<40.40} [{bar}] {(fraction or 0)*100:3.0f}%"
    print(f'\r{text}', end='', flush=True)


def follow(status_path, running):
    """Print the run's progress until the thread running it has finished.

    This is the reader side, and it is deliberately dumb: it knows only the
    path of a status.json. A GUI in another process does exactly this, with
    a timer instead of the loop.
    """
    watcher = StatusWatcher(status_path)
    while running.is_set():
        if watcher.poll() is not None:
            show(*job_fraction(watcher.last))
        time.sleep(POLL_SECONDS)
    if watcher.poll() is not None or watcher.last is not None:
        show(*job_fraction(watcher.last))
    print()


def run_example():
    if not check_prerequisites():
        return

    wa = make_work_area()
    results = {}

    running = threading.Event()
    running.set()

    def solve():
        try:
            results.update(wa.solve({'E': 210000.0}))
        finally:
            running.clear()

    print("Running the graph in OpenCourant_Progress_WA/, following its "
          "status.json:\n")

    # Resolve the path before the run starts: a WorkArea chdirs into its
    # directory, and a thread shares the process' working directory, so a
    # relative path would stop pointing at the same file mid-run. (A reader
    # in a separate process -- a GUI -- never has this problem.)
    status_path = Path(wa.work_area_path).resolve() / STATUS_PATH

    worker = threading.Thread(target=solve)
    worker.start()
    follow(status_path, running)
    worker.join()

    if not results:
        print("The run did not complete; see the log and the deck in "
              f"{wa.work_area_path}/.")
        return

    nodes = results['mesh']['coords'].shape[0]
    speed = np.linalg.norm(results['nodal']['Velocity'], axis=1).max()
    print(f"\npart {PART_ID}: {nodes} nodes, max nodal speed {speed:.1f}")
    print(f"the status file of the finished run is {status_path}")


if __name__ == "__main__":
    run_example()
