"""
A WorkArea inside a SimulationIterator: a subdirectory per job.

This is opencourant_progress.py with one change of shape. There the study's
graph was the solver plus its two readers, so a job directory held the
decks, the solver's files and the job's own bookkeeping side by side. Here
those three actions are wrapped in a WorkArea, and the iterator runs a
graph made of that work area plus one action of our own:

    OpenCourant_Nested/        (results root)
    └── job_0/                 (one per design point)
        ├── iter_variables.json
        ├── actions_output.pkl
        ├── status.json        (the job: rad, mesh, nodal, max_speed)
        └── OpenCourant_Run/   (the work area, emptied at the start of a run)
            ├── cube_TYPE7_0000.rad ...
            ├── rad_run_file_*      (everything the solver writes)
            └── status.json    (the work area alone: rad, mesh, nodal)

Worth knowing before copying this shape:

  * A nested work area's copy_paths are resolved when it runs, by which
    time the process is inside the job directory -- so give it *absolute*
    paths (or the basenames the iterator already copied in). Relative paths
    to the project, which work for a top-level work area, do not.
  * Its results are nested under the work area's name, which is the graph's
    name plus '_WorkArea': out['OpenCourant_Run_WorkArea']['nodal'].
    MathEvaluation is the exception -- it flattens the namespace, so an
    expression can name a nested action directly.
  * Progress, unlike the directories and the results, is *not* nested. A
    work area is pass-through for progress: it holds no entry of its own
    in job_N/status.json and reports the actions inside it there instead.
    So the job's file, and the progress bar fed from it, name the solver
    and show its percentage exactly as the flat shape of
    opencourant_progress.py does -- wrapping the solver in a work area costs
    nothing in what you can watch. The area also writes
    job_N/OpenCourant_Run/status.json with just its own three actions, for a
    GUI following that directory on its own.

Requirements:
  * OpenCourant on the path ('courant_starter' / 'courant_engine');
  * tqdm for the bars: pip install kunene[progress]

Run it from the project root.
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

from kunene.actions import WorkAction
from kunene.graph_actions import WorkFlow, WorkArea
from kunene.opencourant_actions import OpenCourantAnalysis
from kunene.simulation_iterator import SimulationIterator
from kunene.vtk_actions import VTK_MetaData, VTK_NodalFieldData

# absolute, because the work area holding them runs inside a job directory
STARTER_DECK = Path('models/cube_TYPE7_0000.rad').resolve()
ENGINE_DECK  = Path('models/cube_TYPE7_0001.rad').resolve()

STARTER_CMD = 'courant_starter'
ENGINE_CMD  = 'courant_engine'

# The impacting part of the cube model, whose nodes are the ones still
# moving at the end of the run.
PART_ID = 4

AREA_NAME = 'OpenCourant_Run'


class MaxNodalSpeed(WorkAction):
    """An action of our own, outside the work area, reading what came out of it.

    The work area contributes its results as a dict under its own name, so
    this is also what the nesting looks like from the inside.
    """

    def __init__(self, name, area_name):
        super().__init__(name, description='Largest nodal speed of the part')
        self.area_name = area_name

    def solve(self, val_dict=None):
        velocity = val_dict[f'{self.area_name}_WorkArea']['nodal']['Velocity']
        return float(np.linalg.norm(velocity, axis=1).max())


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
              "(pip install kunene[progress]).")

    return ok


def make_iterator(max_workers):
    """The graph of one design point: a work area, and an action after it."""
    run = WorkFlow(AREA_NAME)

    # create_vtk has the anim_to_vtk converter turn the animation files
    # into the VTK files the two readers below take their data from.
    run.add_action(OpenCourantAnalysis(name='rad',
                                       starter_cmd=STARTER_CMD,
                                       starter_input_path=STARTER_DECK,
                                       engine_cmd=ENGINE_CMD,
                                       engine_input_path=ENGINE_DECK,
                                       create_vtk=True))

    run.add_action(VTK_MetaData('mesh', state=-1, required_part_id=PART_ID))
    run.add_action(VTK_NodalFieldData('nodal', state=-1,
                                      required_part_id=PART_ID,
                                      node_quantities=['NODE_ID', 'Velocity']))

    # Everything the solver needs, and everything it writes, in a
    # subdirectory of the job. cleanup=True removes the VTK files once the
    # readers above have had them.
    area = WorkArea(run, copy_paths=[STARTER_DECK, ENGINE_DECK], cleanup=True)

    job = WorkFlow('OpenCourant_Nested')
    job.add_action(area)
    job.add_action(MaxNodalSpeed('max_speed', AREA_NAME))

    return SimulationIterator(job, max_workers=max_workers, clean_start=True)


def run_example():
    if not check_prerequisites():
        return

    itr = make_iterator(max_workers=3)

    # What the nesting looks like on disk, before anything has run.
    print("The directories this study will create:\n")
    itr.print_work_dir()

    design_points = [{'E': e} for e in (190000., 210000., 230000., 250000.)]

    print(f"\n{len(design_points)} design points, 3 jobs at a time.\n")
    results = itr.solve_parallel(design_points, progress_bar=True)

    print("\nResults, from inside and outside the work area:")
    for vals, out in zip(design_points, results):
        nodes = out[f'{AREA_NAME}_WorkArea']['mesh']['coords'].shape[0]
        print(f"  E={vals['E']:.0f} -> part {PART_ID}: {nodes} nodes, "
              f"max nodal speed {out['max_speed']:.1f}")

    root = Path(itr.work_area_path)
    print(f"\nThe whole of job_0 -- the solver in the work area included --"
          f"\nreported itself in {root / 'job_0' / 'status.json'},\nand the "
          f"work area also kept its own three actions in\n"
          f"{root / 'job_0' / AREA_NAME / 'status.json'}.")


if __name__ == "__main__":
    run_example()
