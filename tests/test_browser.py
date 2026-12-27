"""Exercise the actual directory picker, in-page controls and disconnected download."""

import json
import os
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn

from maskdiff.analysis import analyze
from maskdiff.inputs import canonical
from maskdiff.sample import materialize, sample
from maskdiff.web import app


@pytest.fixture
def browser():
    if os.getenv("MASKDIFF_REQUIRE_BROWSER"):
        import playwright.sync_api as pw
    else:
        pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        executable = os.getenv("MASKDIFF_CHROMIUM", p.chromium.executable_path)
        if not Path(executable).is_file():
            if os.getenv("MASKDIFF_REQUIRE_BROWSER"):
                pytest.fail("Chromium installation missing")
            pytest.skip("Install Chromium with python -m playwright install chromium")
        b = p.chromium.launch(executable_path=executable)
        yield b
        b.close()


@pytest.fixture
def server():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        service = uvicorn.Server(uvicorn.Config(app, log_level="error", proxy_headers=False))
        thread = threading.Thread(target=service.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(200):
                if service.started:
                    break
                time.sleep(0.025)
            assert service.started
            yield url, service
        finally:
            service.should_exit = True
            thread.join(timeout=5)


def test_demo_tour(browser, server):
    page = browser.new_page(viewport={"width": 390, "height": 844})
    page.goto(server[0] + "/demo")
    page.locator("#query").fill("no matches")
    for label, hint in [
        ("IoU 1.00", "Both masks"),
        ("One pixel", "blue corner"),
        ("200 pixels", "20 × 10"),
        ("Filled holes", "nine holes"),
    ]:
        page.get_by_role("button", name=label, exact=True).click(timeout=5000)
        assert page.locator("#query").input_value() == ""
        assert hint in page.locator("#hint").inner_text()
        assert page.locator("#outline").is_checked() == (label != "One pixel")
        assert page.locator("#stage svg").count() == 1
        assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
    page.close()


def test_preview_pixel_round_trip(browser):
    import numpy as np

    from maskdiff.report import png

    page = browser.new_page()
    colors = [[0, 0, 0, 0], [44, 101, 115, 255], [253, 122, 86, 255], [106, 179, 255, 255]]
    for width in range(1, 10):
        pixels = np.arange(5 * width, dtype=np.uint8).reshape(5, width) % 4
        decoded = page.evaluate(
            """async data=>{
          const im=new Image();
          im.src="data:image/png;base64,"+data;
          await im.decode();
          const ctx=document.createElement("canvas").getContext("2d");
          ctx.drawImage(im,0,0);
          return Array.from(ctx.getImageData(0,0,im.width,im.height).data);
        }""",
            png(pixels),
        )
        assert decoded == [v for index in pixels.flat for v in colors[index]]
    page.close()


def download(page, selector, path):
    with page.expect_download(timeout=5000) as waiting:
        page.locator(selector).click()
    waiting.value.save_as(path)
    return path.read_bytes()


def test_real_folder_offline_report_and_downloads(browser, server, tmp_path):
    source = tmp_path / "source"
    materialize(source)
    url, service = server
    context = browser.new_context()
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(6000)
    page.goto(url)
    page.locator("#coco").set_input_files(source / "coco.json")
    page.locator("#labels").set_input_files(source / "labels")
    page.locator("#saved").set_input_files(source / "mapping.json")
    page.locator("#review").click()
    page.locator("#rows input").first.wait_for()
    assert "10 of 10 image paths matched" in page.locator("#notice").inner_text()
    assert page.locator("#run").is_disabled()
    page.locator("#confirm").check()
    mapping = download(page, "#saveMap", tmp_path / "map.json")
    assert json.loads(mapping) == sample()[2]
    page.locator("#run").click()
    page.locator("#stage svg").wait_for()
    expected = canonical(analyze(*sample()).metrics)
    assert download(page, "#json", tmp_path / "web.json") == expected
    dest = tmp_path / "offline"
    dest.mkdir()
    path = dest / "report.html"
    download(page, "#save", path)
    service.should_exit = True
    context.set_offline(True)
    page.goto(path.as_uri())
    page.locator("#stage svg").wait_for()
    page.locator("#filter").select_option("invisible")
    assert page.inner_text("#range") == "2 / 10"
    page.locator("#filter").select_option("single")
    assert "tab_021" in page.inner_text("#current")
    page.locator("#filter").select_option("boundary")
    assert "joint" in page.inner_text("#current")
    assert "512 changed edges" in page.inner_text("#details")
    page.locator('[data-mode="original"]').click()
    page.locator("#plus").click()
    assert page.inner_text("#fit") == "Reset"
    page.locator("#filter").select_option("all")
    page.locator("#query").fill("tab_021")
    assert "<1" in page.inner_text("#details")
    page.locator("#query").fill("washer")
    assert "800 / 1,000" in page.inner_text("#details")
    assert download(page, "#json", tmp_path / "offline.json") == expected
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert not errors
    context.close()


def test_notes_only_preview_and_empty_state(browser, tmp_path):
    from maskdiff.report import bundle

    data, files, cfg = sample()
    data["annotations"][-1]["area"] = 1
    job = analyze(data, files, cfg)
    report = tmp_path / "audit.html"
    report.write_bytes(bundle(job, shared=True)["report.html"])
    page = browser.new_page()
    page.goto(report.as_uri())
    page.locator("#filter").select_option("notes")
    assert page.inner_text("#range") == "1 / 10"
    assert "Note · Metadata" in page.inner_text("#details")
    page.locator("#filter").select_option("changed")
    assert page.inner_text("#range") == "6 / 10"
    page.locator("#filter").select_option("issues")
    assert "No matching images" in page.inner_text("#current")
    page.close()


def test_picker_1001_files_with_nested_unicode(browser, server, tmp_path):
    page = browser.new_page()
    page.set_default_timeout(30000)
    data, files, cfg = sample()
    data["images"] = []
    data["annotations"] = []
    files = []
    for i in range(1001):
        key = f"层{i % 3}/item_{i // 3}"
        data["images"].append(dict(id=i, width=4, height=4, file_name=key + ".png"))
        data["annotations"].append(
            dict(id=i, image_id=i, category_id=7, segmentation=[[0, 0, 4, 0, 4, 4, 0, 4]])
        )
        files.append((key + ".txt", "0 0 0 1 0 1 1 0 1"))
        path = tmp_path / "labels" / files[-1][0]
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(files[-1][1], encoding="utf-8")
    (tmp_path / "data.json").write_bytes(canonical(data))
    (tmp_path / "data.yaml").write_text("names: [component, seal]", encoding="utf-8")
    page.goto(server[0])
    page.locator("#coco").set_input_files(tmp_path / "data.json")
    page.locator("#labels").set_input_files(tmp_path / "labels")
    page.locator("#yaml").set_input_files(tmp_path / "data.yaml")
    page.locator("#review").click()
    page.locator("#confirm").check()
    page.locator("#run").click()
    page.locator("#stage svg").wait_for()
    assert download(page, "#json", tmp_path / "large.json") == canonical(
        analyze(data, files, cfg).metrics
    )
    assert "1,001" in page.inner_text("#kpis")
    page.close()
