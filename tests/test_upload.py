from pathlib import Path

import pytest

from python_uia import UIA, Capability, Expectation


async def test_upload_verifies_files_on_input_and_file_chooser(
    uia: UIA, site: str, tmp_path: Path
) -> None:
    first = tmp_path / "sample-one.txt"
    first.write_text("first sample", encoding="utf-8")
    second = tmp_path / "sample-two.txt"
    second.write_text("second sample", encoding="utf-8")
    async with uia.session() as session:
        page = await session.new_page()
        await page.goto(site + "/upload-controls.html")
        direct = await page.find(role="input", name="Attach documents")
        assert Capability.UPLOAD in direct.capabilities
        result = await page.upload(
            direct.uia_id,
            first,
            second,
            expect=Expectation(visible_text="Files attached: sample-one.txt, sample-two.txt"),
        )
        assert result.verified
        assert result.evidence == ("selected_files", "visible_text")

        chooser = await page.find(role="button", name="Add photo")
        probe = await page.probe_file_chooser(chooser.uia_id)
        assert probe.verified and probe.evidence == ("file_chooser",)
        assert await page._page.locator("#private-field").evaluate("el => el.files.length") == 0
        result = await page.upload(
            chooser.uia_id,
            second,
            expect=Expectation(visible_text="Files attached: sample-two.txt"),
        )
        assert result.verified
        assert result.evidence == ("selected_files", "visible_text")
        assert second.name not in result.model_dump_json()
        with pytest.raises(ValueError, match="existing regular file"):
            await page.upload(chooser.uia_id, tmp_path / "missing.txt")
