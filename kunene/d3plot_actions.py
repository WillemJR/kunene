import os
import numpy as np
import json
import subprocess
from pathlib import Path

import kunene.args
from kunene.actions import WorkAction, rename_deprecated_kwarg
from kunene.errors import MissingPathError, DataNotFoundError, ParameterError
from kunene.graph_actions import WorkFlow

import logging
logger = logging.getLogger(__name__)

# WHY NOT USE lsreader; still supported? VTK better for OpenCourant

from lasso.dyna import D3plot, ArrayType, FilterType
logging.getLogger( 'lasso' ).setLevel( logging.WARNING )


# TODO: remove the deprecated argument names in 2.0.0 (see 'todo').
def _check_field_kwargs( name, kwargs, old_name ):
    """
    Rename the deprecated argument `old_name` to 'quantity' (a str) or 'quantities' (a list of str),
    whichever the action takes, and raise ParameterError when 'state' is given but is not an integer,
    'quantity' is not a string, or 'quantities' is not a list of strings.
    """
    new_name = 'quantity' if old_name == 'component' else 'quantities'
    rename_deprecated_kwarg( f"d3plot action '{name}'", kwargs, old_name, new_name )
    state = kwargs.get( 'state' )
    if 'state' in kwargs and ( isinstance( state, bool ) or not isinstance( state, (int, np.integer) ) ):
        raise ParameterError( f"'state' of '{name}' must be an integer (-1 is the last state), not {state!r}." )
    quantity = kwargs.get( 'quantity' )
    if 'quantity' in kwargs and not isinstance( quantity, str ):
        raise ParameterError( f"'quantity' of '{name}' must be a string, not {quantity!r}." )
    quantities = kwargs.get( 'quantities' )
    if 'quantities' in kwargs and ( isinstance( quantities, str ) or
                                    not all( isinstance( q, str ) for q in quantities ) ):
        raise ParameterError( f"'quantities' of '{name}' must be a list of strings, not {quantities!r}." )

def _missing_data_error( action, d3p, names ):
    """ DataNotFoundError saying which of `names` is not in the d3plot, or which state is out of range. """
    state = action.kwargs.get( 'state' )
    missing = [ n for n in names if n not in d3p.arrays ]
    if missing:
        msg = f'{missing} not in d3plot. Available: {sorted( d3p.arrays.keys() )}'
    else:
        n_states = min( d3p.arrays[n].shape[0] for n in names )
        msg = f'State {state} requested. Data has {n_states} states. Note that first state has index 0.'
    msg = f"Requested data not available in d3plot for '{action.name}': {msg}"
    logger.error( msg )
    return DataNotFoundError( msg )

def _varies_over_states( d3p, arr ):
    """
    True when the nodal array `arr` holds one entry per state, i.e. has shape (n_states, n_nodes, ...):
    node_displacement (n_states, n_nodes, 3) or a scalar field (n_states, n_nodes). False for a static
    array such as node_coordinates (n_nodes, 3) or node_ids (n_nodes,). The shape is checked rather than
    ndim alone, since a scalar field and node_coordinates are both 2-D.
    """
    if 'node_ids' not in d3p.arrays:
        return arr.ndim > 2
    n_nodes = len( d3p.arrays['node_ids'] )
    return arr.ndim >= 2 and arr.shape[0] == d3p.n_timesteps and arr.shape[1] == n_nodes

def _nodal_state_data( d3p, quantity, state ):
    """ The nodal array `quantity` at `state`, or the whole array when it does not vary over the states. """
    arr = d3p.arrays[quantity]
    return arr[state] if _varies_over_states( d3p, arr ) else arr


class d3plot_File(WorkFlow):
    """
    This opens the d3plot file for data extractions.
    The subsequent d3plot read operations must be added using methods on this method.

    Args:
        name (str):
        d3plot_rootname (str): Default is 'd3plot'.
    Returns:
        success (bool):
    """

    def __init__( self, name, d3plot_rootname='d3plot' ):
        super().__init__( name )
        self.d3plot_rootname = d3plot_rootname
        self.description = f'D3plot file reader for {d3plot_rootname}'

    def solve( self,  val_dict=None ):
        fname = self.d3plot_rootname 
        if not Path( fname ).exists():
            msg =  f"Cannot open '{fname}'. No such file in {Path.cwd()}"
            logger.error( msg )
            raise MissingPathError( msg )

        self.d3plot =  D3plot( fname )
        return super().solve( val_dict ) # returns results for children
        
    def _node_idx_for_part( self, pid ):
        #f1 =  self._node_idx_for_shells_in_part(pid) # TODO maybe cache?
        #f2 = self.d3plot.get_part_filter( FilterType.SHELL, part_ids=[pid] )

        f1 = self.d3plot.get_part_filter( FilterType.NODE, part_ids=[pid] )

        return f1

    def _part_only_nodal( self,  pid , data ):
        node_mask = self.d3plot.get_part_filter( FilterType.NODE, part_ids=[pid] )
        if data.ndim == 1:
            return data[ node_mask ]
        else:
            return data[ node_mask ]

    def _part_only_element( self,  element_type,  pid , data ):
        mask = self.d3plot.get_part_filter( element_type, part_ids=[pid] )
        if data.ndim == 1:
            return data[ mask ]
        else:
            return data[ mask ]

    def num_state( self ):
        return self.d3plot.n_timesteps

    def meta_data( self ):
        d3p = self.d3plot

        node_ids = d3p.arrays['node_ids']
        coords = d3p.arrays['node_coordinates']
        cells = None
        return {'node_ids':node_ids, 'cells':cells, 'coords':coords}

    @staticmethod
    def check_if_d3plot_child(cls):
        assert isinstance( cls.parent, d3plot_File  ), f'd3plot extraction \'{cls.name}\' must be created using D3PlotOperations.add_action'

    def PartMetaData(self, name, *args, **kwargs):
        # outdated meta_data?
        return self.add_action(_d3plot_PartMetaData(name, *args, **kwargs))

    def NodalField(self, name, *args, **kwargs):
        """
        Arguments:
            state (int): -1 is last
            quantity (str): e.g. 'node_displacement'
            required_part_id (int): optional
        Returns:
            Nodal field data
        """
        return self.add_action(_d3plot_NodalFieldData(name, *args, **kwargs))

    def MultNodalField(self, name, *args, **kwargs):
        return self.add_action(_d3plot_MultNodalFieldData(name, *args, **kwargs))

    def MultElementNodalField(self, name, *args, **kwargs):
        return self.add_action(_d3plot_MultElementNodalFieldData(name, *args, **kwargs))

    def MultElementField(self, name, *args, **kwargs):
        return self.add_action(_d3plot_MultElementFieldData(name, *args, **kwargs))

    def NodalValue(self, name, *args, **kwargs):
        """
        Arguments:
            nid (int) :
            state (int) :
            quantity (str) : e.g. 'node_displacement'
        Returns:
            value at node
        """
        return self.add_action(_d3plot_NodalValue(name, *args, **kwargs))

    def NodalHistory(self, name, *args, **kwargs):
        """
        Arguments:
            nid (int) :
            quantity (str) : e.g. 'node_displacement'; must vary over the states
        Returns:
            (times, values): times (n_states,), values (n_states, ...), the history at the node
        """

        return self.add_action(_d3plot_NodalHistory(name, *args, **kwargs))


class _d3plot_PartMetaData(WorkAction):
    # may be outdated
    """
    Retrieves the meta_data.

    Arguments:
            required_part_id (int):
    Returns:
            node ids, cell conn
    """
    def solve( self,  val_dict=None ):
        d3p = self.parent.d3plot

        node_ids = d3p.arrays['node_ids']
        coords = d3p.arrays['node_coordinates']
        cells = None
        return {'node_ids':node_ids, 'cells':cells, 'coords':coords}



class _d3plot_NodalFieldData(WorkAction):
    """
    Arguments:
        state (int): -1 is last
        quantity (str): e.g. 'node_displacement'
        required_part_id (int): optional
    Returns:
        Nodal field data
    """

    def __init__( self, name, *args, **kwargs ):
        super().__init__( name )
        _check_field_kwargs( name, kwargs, 'component' )
        self.args= args
        self.kwargs= kwargs
        self.description = f'D3plot nodal field {kwargs.get("quantity", "")} at state {kwargs.get("state", "")}'

    def solve( self,  val_dict=None ):
        d3plot_File.check_if_d3plot_child(self)
        d3p = self.parent.d3plot
        try:
            data = _nodal_state_data( d3p, self.kwargs['quantity'], self.kwargs['state'] )
        except (KeyError, IndexError) as e:
            raise _missing_data_error( self, d3p, [self.kwargs['quantity']] ) from e
        if 'required_part_id' in self.kwargs:
            data = self.parent._part_only_nodal( self.kwargs['required_part_id'], data ) 
        return data


class _d3plot_MultNodalFieldData(WorkAction):
    """
    Arguments:
        state (int): -1 is last
        quantities (list of str):
        required_part_id (int): optional
    Returns:
        nodal field data
    """

    def __init__( self, name, *args, **kwargs ):
        super().__init__( name )
        _check_field_kwargs( name, kwargs, 'node_data_names' )
        self.args= args
        self.kwargs= kwargs
        self.description = f'D3plot multiple nodal fields {kwargs.get("quantities", [])} at state {kwargs.get("state", "")}'

    def solve( self,  val_dict=None ):
        d3plot_File.check_if_d3plot_child(self)
        d3p = self.parent.d3plot
        try:
            data = { k:_nodal_state_data( d3p, k, self.kwargs['state'] ) for k in self.kwargs['quantities'] }
        except (KeyError, IndexError) as e:
            raise _missing_data_error( self, d3p, self.kwargs['quantities'] ) from e
        if 'required_part_id' in self.kwargs:
            data = {k: self.parent._part_only_nodal( self.kwargs['required_part_id'], dat ) for k,dat in data.items()}
        return data

class _d3plot_MultElementNodalFieldData(WorkAction):
    """
    Arguments:
        state (int): -1 is last
        required_part_id (int):
        quantities (list of str):
    Returns:
        nodal field data
    """

    def __init__( self, name, *args, **kwargs ):
        super().__init__( name )
        _check_field_kwargs( name, kwargs, 'element_nodal_data_names' )
        self.args= args
        self.kwargs= kwargs
        self.description = f'D3plot multiple element-nodal fields {kwargs.get("quantities", [])} at state {kwargs.get("state", "")}'

    def solve( self,  val_dict=None ):
        d3plot_File.check_if_d3plot_child(self)
        d3p = self.parent.d3plot
        try:
            data = { k:d3p.arrays[k][self.kwargs['state']] if d3p.arrays[k].ndim > 1 else d3p.arrays[k] for k in self.kwargs['quantities'] }
        except (KeyError, IndexError) as e:
            raise _missing_data_error( self, d3p, self.kwargs['quantities'] ) from e
        if 'required_part_id' in self.kwargs:
            data = {k: self.parent._part_only_element( self.kwargs['element_type'], self.kwargs['required_part_id'], dat ) for k,dat in data.items()}
        # convert to element nodal
        assert 0, 'TODO convert to element nodal'
        return data


class _d3plot_MultElementFieldData(WorkAction):
    """
    Arguments:
        state (int): -1 is last
        required_part_id (int):
        quantities (list of str):
    Returns:
        element field data
    """

    def __init__( self, name, *args, **kwargs ):
        super().__init__( name )
        _check_field_kwargs( name, kwargs, 'element_data_names' )
        self.args= args
        self.kwargs= kwargs
        self.description = f'D3plot multiple element fields {kwargs.get("quantities", [])} at state {kwargs.get("state", "")}'

    def solve( self,  val_dict=None ):
        d3plot_File.check_if_d3plot_child(self)
        d3p = self.parent.d3plot
        try:
            data = { k:d3p.arrays[k][self.kwargs['state']] if d3p.arrays[k].ndim > 1 else d3p.arrays[k] for k in self.kwargs['quantities'] }
        except (KeyError, IndexError) as e:
            raise _missing_data_error( self, d3p, self.kwargs['quantities'] ) from e
        if 'required_part_id' in self.kwargs:
            data = {k: self.parent._part_only_element( self.kwargs['element_type'], self.kwargs['required_part_id'], dat ) for k,dat in data.items()}
        return data



class _d3plot_NodalValue( _d3plot_NodalFieldData):

    def solve( self,  val_dict=None ):
        data = super().solve( val_dict )

        assert 'nid' in self.kwargs, '\'nid\' is an required argument for d3plot_NodalValue.' 
        assert 'required_part_id' not in self.kwargs, '\'required_part_id\' is not allowed for d3plot_NodalValue.' 

        nids = self.parent.meta_data()['node_ids']
        if len( data ) != len( nids ):
            raise DataNotFoundError( f"'Is {self.kwargs['quantity']}' extracted for '{self.name}' nodal data?: "
                                     f'it has {len( data )} entries, but the d3plot has {len( nids )} nodes.' )
        w = np.where( nids == self.kwargs['nid'] )[0]

        if len(w) == 0:
            raise DataNotFoundError( f'Node with id {self.kwargs["nid"]} not found in d3plot.' )

        data = data[w][0]
        #assert 'idx' in self.kwargs, '\'idx\' is an required argument for d3plot_NodalValue.' 
        return data


class _d3plot_NodalHistory( _d3plot_NodalValue):
    """
    Arguments:
        nid (int) :
        quantity (str) : e.g. 'node_displacement'; must vary over the states
    Returns:
        (times, values): times is an array (n_states,), values an array (n_states, ...), e.g.
        (n_states, 3) for node_displacement and (n_states,) for a scalar field
    """

    def __init__( self, name, *args, **kwargs ):
        super().__init__( name, *args, **kwargs )
        self.description = f'D3plot nodal history {kwargs.get("quantity", "")} at node {kwargs.get("nid", "")}'

    def solve( self,  val_dict=None ):
        d3plot_File.check_if_d3plot_child(self)

        assert 'nid' in self.kwargs, '\'nid\' is an required argument for d3plot_NodalHistory.'
        assert 'required_part_id' not in self.kwargs, '\'required_part_id\' is not allowed for d3plot_NodalHistory.'

        d3p = self.parent.d3plot
        quantity = self.kwargs['quantity']
        try:
            arr = d3p.arrays[quantity]
        except KeyError as e:
            raise _missing_data_error( self, d3p, [quantity] ) from e
        if not _varies_over_states( d3p, arr ):
            raise DataNotFoundError( f"'{quantity}' requested for '{self.name}' does not vary over the states: "
                                     f'it has shape {arr.shape}, the d3plot has {d3p.n_timesteps} states.' )

        nids = self.parent.meta_data()['node_ids']
        w = np.where( nids == self.kwargs['nid'] )[0]
        if len(w) == 0:
            raise DataNotFoundError( f'Node with id {self.kwargs["nid"]} not found in d3plot.' )

        return d3p.arrays['timesteps'], arr[:, w[0]]
