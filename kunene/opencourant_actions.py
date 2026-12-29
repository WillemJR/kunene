"""Execution of OpenCourant, the successor of OpenRadioss.

The classes here share the code of their Radioss counterparts in
:mod:`kunene.radioss_actions` and :mod:`kunene.radioss_using_dyna_inp`; override
their methods here where OpenCourant comes to differ. The run-file names
(``rad_run_file*``) are the same, so the other CSV readers in
:mod:`kunene.radioss_actions` and the readers in :mod:`kunene.vtk_actions` work
on the results of either.
"""
import kunene.args
from kunene.radioss_actions import RadiossAnalysis, RadiossCSVHistory
from kunene.radioss_using_dyna_inp import RadiossUsingDynaInput


class OpenCourantAnalysis(RadiossAnalysis):

    """ Runs an OpenCourant simulation.

        Args:
            name (str): A name for this action.
            starter_cmd (str or list): path to OpenCourant executable or command. Command may include arguments 'courant_starter -np 1 -nt 4'
                or ['courant_starter', '-np', '1', '-nt', '4']. See :mod:`kunene.util.command`.
            starter_input_path (str): OpenCourant keyword file. Possibly parameterized.
            engine_cmd (str or list): as starter_cmd, for the engine.
            engine_input_path (str): OpenCourant input file.

        The other arguments are those of
        :class:`kunene.radioss_actions.RadiossAnalysis`.
    """

    _solver_name = 'OpenCourant'

    def __init__( self, name,
                  starter_cmd='courant_starter',
                  starter_input_path=kunene.args.RADIOSS_DFLT_FNAME,
                  engine_cmd='courant_engine',
                  engine_input_path=None,
                  create_d3plot=False,
                  create_vtk=False,
                  to_vtk_cmd='anim_to_vtk_linux64_gf',
                  create_csv=False,
                  to_csv_cmd='th_to_csv_linux64_gf',
                  keep=None ):

        super().__init__( name,
                          starter_cmd=starter_cmd,
                          starter_input_path=starter_input_path,
                          engine_cmd=engine_cmd,
                          engine_input_path=engine_input_path,
                          create_d3plot=create_d3plot,
                          create_vtk=create_vtk,
                          to_vtk_cmd=to_vtk_cmd,
                          create_csv=create_csv,
                          to_csv_cmd=to_csv_cmd,
                          keep=keep )


class OpenCourantUsingDynaInput(RadiossUsingDynaInput):

    """ Runs an LS-DYNA deck using OpenCourant.
        A command/script running the LS-DYNA deck using OpenCourant must be provided.
        The script should be usable as, for example, 'openC_dyna_inp zug_test3_RS.k 1'

        The arguments are those of
        :class:`kunene.radioss_using_dyna_inp.RadiossUsingDynaInput`.
    """

    _solver_name = 'OpenCourant'


class OpenCourantCSVHistory(RadiossCSVHistory):

    """ Extraction of OpenCourant history from the time-history CSV.

        The arguments and the returned value are those of
        :class:`kunene.radioss_actions.RadiossCSVHistory`.
    """

    _solver_name = 'OpenCourant'
