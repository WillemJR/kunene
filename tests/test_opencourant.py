import shutil
from pathlib import Path

import pytest

from kunene import load_workflow, save_workflow
from kunene.opencourant_actions import (OpenCourantAnalysis, OpenCourantCSVHistory,
                                        OpenCourantUsingDynaInput)
from kunene.graph_actions import WorkFlow

MODELS = Path(__file__).parent.parent / 'models'
STARTER = MODELS / 'cube_TYPE7_0000.rad'
ENGINE = MODELS / 'cube_TYPE7_0001.rad'


def _action(**kwargs):
    return OpenCourantAnalysis('oc', starter_input_path=str(STARTER),
                               engine_input_path=str(ENGINE), **kwargs)


def test_defaults_run_opencourant():
    oc = _action()
    assert oc.starter_cmd == 'courant_starter'
    assert oc.engine_cmd == 'courant_engine'
    assert oc.description.startswith('OpenCourant analysis')


def test_spec_round_trip(tmp_path):
    path = tmp_path / 'oc.json'
    save_workflow(_action(create_csv=True), path)
    oc = load_workflow(path)
    assert type(oc) is OpenCourantAnalysis
    assert oc.create_csv is True


@pytest.mark.parametrize('action', [
    OpenCourantUsingDynaInput('oc', cmd='openC_dyna_inp', input_path='spring.k',
                              create_csv=True),
    OpenCourantCSVHistory('oc', select={'quantity': 'EXTERNAL WORK'})])
def test_spec_round_trip_of_shared_actions(tmp_path, action):
    assert action.description.startswith('OpenCourant')
    path = tmp_path / 'oc.json'
    save_workflow(action, path)
    loaded = load_workflow(path)
    assert type(loaded) is type(action)
    assert loaded.to_spec() == action.to_spec()


@pytest.mark.skipif(
    not (STARTER.exists() and ENGINE.exists()
         and all(shutil.which(c) for c in ('courant_starter', 'courant_engine',
                                           'th_to_csv_linux64_gf'))),
    reason='needs OpenCourant and the cube model')
def test_run(tmp_path, monkeypatch):
    for f in (STARTER, ENGINE):
        shutil.copy(f, tmp_path)
    monkeypatch.chdir(tmp_path)
    wf = WorkFlow('OpenCourant_WorkFlow')
    wf.add_action(_action(create_csv=True))
    wf.add_action(OpenCourantCSVHistory('hist', select={'quantity': 'EXTERNAL WORK'}))
    out = wf.solve({})
    assert out['oc'] is True
    assert out['hist'].shape[0] == 2


@pytest.mark.skipif(
    not all(shutil.which(c) for c in ('openC_dyna_inp', 'th_to_csv_linux64_gf')),
    reason='needs OpenCourant')
def test_run_dyna_input(tmp_path, monkeypatch):
    shutil.copy(Path(__file__).parent / 'spring.k', tmp_path)
    monkeypatch.chdir(tmp_path)
    wf = WorkFlow('OpenCourant_Dyna')
    wf.add_action(OpenCourantUsingDynaInput('oc', cmd='openC_dyna_inp',
                                            input_path='spring.k', create_csv=True))
    wf.add_action(OpenCourantCSVHistory('hist', select={'quantity': 'EXTERNAL WORK'}))
    out = wf.solve({'floatpar1': 1.5, 'intpar2': 800})
    assert out['oc'] is True
    assert out['hist'].shape[0] == 2
