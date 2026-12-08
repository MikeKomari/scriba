from pathlib import Path

from openapi_spec_validator import validate
from openapi_spec_validator.readers import read_from_filename

SPEC = Path(__file__).resolve().parents[1] / "api" / "openapi.yaml"


def test_contract_is_valid_openapi() -> None:
    validate(read_from_filename(str(SPEC))[0])
