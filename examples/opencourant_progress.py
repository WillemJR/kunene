"""
Watching an OpenCourant study run: the progress bars of a parallel sweep.

A SimulationIterator with max_workers > 1 reports itself in the terminal as
a tqdm bar counting the jobs of the batch, and under it one bar per job
running right now:

    OpenCourant_Progress_Iter:  50%|█████     | 3/6 [00:59<00:46, 15.4s/job]
      job_3  rad 1 of 3: time 1.9663 of 2 (98%)       33%|███▎      |
      job_4  rad 1 of 3: time 1.7332 of 2 (87%)       29%|██▉       |
      job_5  mesh 2 of 3                              67%|██████▋   |

The two percentages on a job's line are different things, which is the point
of this example:

  * ``rad 1 of 3`` names the action running now and its place in the graph,
    and the percentage in brackets is that action's own progress -- here the
    OpenCourant starter/engine, whose stdout is tailed for its simulation
    time and read against the stop time of the /RUN card;
  * the bar's own percentage is the *job's*, averaged over all the actions of
    the graph. This graph has three -- the solver and two readers of the VTK
    files it writes -- so a solver at 98% leaves the job at 33%, and the job
    steps to 67% and 100% as the readers finish.

The bars are only the terminal view. Every run also writes a status.json into
each work directory, which is what a GUI (or kunene.progress.watch_run) reads
-- so the same progress is available when this runs without a terminal.

Requirements:
  * OpenCourant on the path ('courant_starter' / 'courant_engine');
  * tqdm for the bars: pip install kunene[progress]

Run it from the project root. Results go into OpenCourant_Progress/job_N/;
clean_start=True means a re-run starts from an empty directory. The VTK
files are bulk output -- about 2.5 MB per job here -- so the iterator is
given a Cleanup policy, which deletes them once the graph of that job has
run and the readers have taken what they need.

If the jobs finish too quickly to see the bars move, raise the stop time on
the /RUN card of models/cube_TYPE7_0001.rad.
"""

import logging
logging.basicConfig(level=logging.WARNING)

import shutil
import sys
from pathlib import Path

# Run against the kunene this example ships with, not another copy that
# happens to be installed in the environment.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np

from kunene.graph_actions import WorkFlow
from kunene.opencourant_actions import OpenCourantAnalysis
from kunene.simulation_iterator import SimulationIterator
from kunene.vtk_actions import VTK_MetaData, VTK_NodalFieldData

STARTER_DECK = Path('models/cube_TYPE7_0000.rad')
ENGINE_DECK  = Path('models/cube_TYPE7_0001.rad')

STARTER_CMD = 'courant_starter'
ENGINE_CMD  = 'courant_engine'

# The impacting part of the cube model, whose nodes are the ones still
# moving at the end of the run.
PART_ID = 4


def check_prerequisites():
    """Say what is missing rather than fail deep inside a forked job."""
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

    try:
        import tqdm                                      # noqa: F401
    except ImportError:
        print("Note: tqdm is not installed, so there will be no bars "
              "(pip install kunene[progress]). The run itself, and the "
              "status.json files it writes, are unaffected.")

    if not sys.stderr.isatty():
        print("Note: stderr is not a terminal. progress_bar=True asks for the "
              "bars anyway; follow kunene.progress.watch_run instead when "
              "the output is redirected.")

    return ok


def make_iterator(max_workers):
    """The graph of one design point: run the solver, then read its results.

    Three actions, so a job's bar is at a third when the solver has
    finished -- which is what makes the difference between the two
    percentages visible.
    """
    wf = WorkFlow('OpenCourant_Progress')

    # create_vtk has the anim_to_vtk converter turn the animation files
    # into the VTK files the two readers below take their data from.
    wf.add_action(OpenCourantAnalysis(name='rad',
                                      starter_cmd=STARTER_CMD,
                                      starter_input_path=STARTER_DECK,
                                      engine_cmd=ENGINE_CMD,
                                      engine_input_path=ENGINE_DECK,
                                      create_vtk=True))

    # The mesh of the part, and its nodal results at the last state.
    wf.add_action(VTK_MetaData('mesh', state=-1, required_part_id=PART_ID))
    wf.add_action(VTK_NodalFieldData('nodal', state=-1,
                                     required_part_id=PART_ID,
                                     node_quantities=['NODE_ID', 'Velocity']))

    return SimulationIterator(wf,
                              copy_paths=[STARTER_DECK, ENGINE_DECK],
                              max_workers=max_workers,
                              clean_start=True,
                              # the VTK files, once they have been read
                              cleanup=True)


def run_example():
    if not check_prerequisites():
        return

    # The deck's &E parameter, swept over six design points.
    design_points = [{'E': e} for e in (190000., 200000., 210000., 215000.,
                                        220000., 230000., 240000.)]

    itr = make_iterator(max_workers=3)

    print(f"{len(design_points)} design points, 3 jobs at a time.\n"
          f"Watch the bars: the bracketed percentage is the solver's, the "
          f"bar's own is the whole job.\n")

    # progress_bar=True insists on the bars (and warns when tqdm is missing);
    # the default None shows them when tqdm is there and stderr is a terminal.
    results = itr.solve_parallel(design_points, progress_bar=True)

    print("\nResults read back from the VTK files:")
    for vals, out in zip(design_points, results):
        nodes = out['mesh']['coords'].shape[0]
        speed = np.linalg.norm(out['nodal']['Velocity'], axis=1).max()
        print(f"  E={vals['E']:.0f} -> part {PART_ID}: {nodes} nodes, "
              f"max nodal speed {speed:.1f}")

    # The same progress a GUI reads, left behind on disk.
    root = Path(itr.work_area_path)
    print(f"\nEach job left its own status.json:")
    for status in sorted(root.glob('job_*/status.json')):
        print(f"  {status}")
    print(f"and the batch reported itself in {root / 'status.json'}.")


if __name__ == "__main__":
    run_example()
