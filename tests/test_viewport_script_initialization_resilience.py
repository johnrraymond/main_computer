from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "main_computer" / "web" / "applications" / "scripts"
APPS = ROOT / "main_computer" / "web" / "applications" / "apps"
SHELL = ROOT / "main_computer" / "web" / "applications.html"


def test_calculator_spa_controller_is_not_loaded():
    shell = SHELL.read_text(encoding="utf-8")
    assert "<!-- @include applications/scripts/calculator.js -->" not in shell
    assert "<!-- @include applications/apps/calculator.html -->" not in shell
    assert not (SCRIPTS / "calculator.js").exists()
    assert (ROOT / "mcel_apps/calculator/application.html").is_file()
    assert (ROOT / "mcel_apps/calculator/application.js").is_file()


def test_application_routing_does_not_read_website_builder_lexical_state_before_initialization() -> None:
    routing = (SCRIPTS / "app-routing.js").read_text(encoding="utf-8")
    website_builder = (SCRIPTS / "website-builder.js").read_text(encoding="utf-8")

    assert 'typeof websiteBuilderStateModel !== "undefined"' not in routing
    assert "window.MainComputerWebsiteBuilderRouteState?.selectedSiteId" in routing
    assert "window.MainComputerWebsiteBuilderRouteState = Object.freeze({" in website_builder
    assert "return websiteBuilderStateModel.selectedSiteId;" in website_builder
