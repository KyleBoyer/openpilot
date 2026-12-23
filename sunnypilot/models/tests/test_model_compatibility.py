from cereal import custom
from openpilot.sunnypilot.models.fetcher import ModelFetcher
from openpilot.sunnypilot.models.helpers import get_active_model_runner


def test_previous_tici_selection_falls_back_to_stock(mocker):
  params = mocker.Mock()
  params.get.side_effect = {"ModelRunnerTypeCache": "2", "ModelManager_ActiveBundle": {
    "minimumSelectorVersion": 10, "runner": "tinygrad",
  }}.get
  assert get_active_model_runner(params, force_check=True) == custom.ModelManagerSP.Runner.stock


def test_wrong_tinygrad_catalog_is_never_used(mocker):
  fetcher = ModelFetcher(mocker.Mock())
  stale = {"tinygrad_ref": "old", "bundles": [{}]}
  fetcher.model_cache = mocker.Mock()
  fetcher.model_cache.get.return_value = stale, False
  response = mocker.patch("openpilot.sunnypilot.models.fetcher.requests.get").return_value
  response.json.return_value = stale
  assert fetcher.get_available_bundles() == []
  response.json.assert_called_once()
  fetcher.model_cache.set.assert_not_called()
