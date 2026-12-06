import pytest

from examples.framework_sample import FRAMEWORKS, save_draft
from python_uia import UIA


@pytest.mark.parametrize("framework", FRAMEWORKS)
async def test_same_workflow_on_real_frameworks(uia: UIA, frameworks: str, framework: str) -> None:
    async with uia.session() as session:
        result = await save_draft(session, f"{frameworks}/{framework}", "Framework draft")
        assert result["result"] == "verified"
