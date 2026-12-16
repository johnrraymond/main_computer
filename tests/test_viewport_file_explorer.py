from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
from unittest.mock import patch
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from main_computer import viewport_routes_file_explorer as file_routes
from main_computer.config import MainComputerConfig
from main_computer.viewport import APPLICATIONS_INDEX_HTML, ViewportServer, _application_route_target


FIXTURE_WINDOWS_USER = "fixture-user"
FIXTURE_DESKTOP_RELATIVE = f"Users/{FIXTURE_WINDOWS_USER}/Desktop"
FIXTURE_DESKTOP_NOTE_RELATIVE = f"{FIXTURE_DESKTOP_RELATIVE}/notes.txt"


class ViewportFileExplorerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.repo = Path(self.tempdir.name)
        (self.repo / "main_computer").mkdir()
        (self.repo / "main_computer" / "app.py").write_text("print('hello')\n", encoding="utf-8")
        (self.repo / "notes.md").write_text("# Notes\n", encoding="utf-8")
        (self.repo / "budget.csv").write_text("A,B\n1,2\n", encoding="utf-8")
        (self.repo / "binary.bin").write_bytes(b"\x00\x01\x02\x03")
        (self.repo / "large.txt").write_text("x" * (600 * 1024), encoding="utf-8")
        (self.repo / "z-file.txt").write_text("z\n", encoding="utf-8")
        (self.repo / "a-dir").mkdir()
        game_projects = self.repo / "game_projects"
        game_projects.mkdir()
        (game_projects / "project.json").write_text("{}", encoding="utf-8")
        self.server = ViewportServer(("127.0.0.1", 0), MainComputerConfig(workspace=self.repo), verbose=False)
        self.server.debug_root = self.repo.resolve()
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.tempdir.cleanup()

    def _get(self, path: str) -> dict[str, object]:
        with urlopen(f"{self.base}{path}", timeout=5) as response:
            return json.loads(response.read().decode("utf-8"))

    def _post(self, path: str, payload: dict[str, object] | None = None) -> dict[str, object]:
        return self._post_to(self.base, path, payload)

    @staticmethod
    def _post_to(base: str, path: str, payload: dict[str, object] | None = None) -> dict[str, object]:
        request = Request(
            f"{base}{path}",
            data=json.dumps(payload or {}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request, timeout=5) as response:
            return json.loads(response.read().decode("utf-8"))

    def _post_error(self, path: str, payload: dict[str, object] | None = None) -> HTTPError:
        request = Request(
            f"{self.base}{path}",
            data=json.dumps(payload or {}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(HTTPError) as raised:
            urlopen(request, timeout=5)
        return raised.exception

    def test_page_hooks_and_route(self) -> None:
        from main_computer.mcel_semantic_other_apps_host import compile_semantic_app

        # Assert the canonical child route, not the retired desktop widget.
        with urlopen(f"{self.base}/applications/file-explorer?mcel-shell-child=1", timeout=30) as response:
            self.assertEqual(response.status, 200)
            html = response.read().decode("utf-8")
        for text in (
            'id="mcel-workbench"', 'id="mcel-workbench-ir"',
            "/api/applications/file-explorer/roots", "/api/applications/file-explorer/list",
            "/api/applications/file-explorer/read", "/api/applications/file-explorer/search",
        ):
            self.assertIn(text, html, text)
        for retired in ('id="file-explorer-app"', 'FILE_EXPLORER_WUNDERBAUM_VERSION',
                        'function systemFileExplorerLoadWunderbaum()'):
            self.assertNotIn(retired, APPLICATIONS_INDEX_HTML, retired)
            self.assertNotIn(retired, html, retired)
        ir = compile_semantic_app("file-manager")
        self.assertEqual(ir['application']['appId'], 'file-explorer')
        self.assertEqual({c['risk'] for c in ir['capabilities']}, {'external-read'})
        self.assertTrue({'intent:enter-directory', 'intent:search', 'intent:preview-entry'}
                        <= {i['id'] for i in ir['intents']})
        self.assertEqual(_application_route_target("/applications/file-explorer"), "file-explorer")
        self.assertIsNone(_application_route_target("/applications/not-a-real-app"))

    def test_roots_endpoint_returns_workspace(self) -> None:
        data = self._post("/api/applications/file-explorer/roots")
        root_ids = {item["id"] for item in data["roots"]}

        self.assertTrue(data["ok"])
        self.assertIn("workspace", root_ids)
        self.assertTrue(any(item["main_computer_purview"] for item in data["roots"]))

    def test_windows_drive_inventory_uses_only_assigned_letters(self) -> None:
        import ctypes

        mask = (1 << 2) | (1 << 25)  # C and Z, not all 26 letters.
        with patch.object(ctypes, "WinDLL", create=True) as library:
            native = library.return_value.GetLogicalDrives
            native.return_value = mask
            with patch.object(file_routes, "Path", wraps=Path) as paths:
                candidates = file_routes._native_windows_drive_candidates()
            self.assertEqual(candidates, {"drive-c": Path("C:/"), "drive-z": Path("Z:/")})
            self.assertEqual([call.args[0] for call in paths.call_args_list], ["C:/", "Z:/"])
            native.assert_called_once_with()
            library.assert_called_once_with("kernel32", use_last_error=True)

    def test_known_root_browse_does_not_enumerate_roots_per_entry(self) -> None:
        mixin = file_routes.ViewportFileExplorerRoutesMixin
        original = mixin._file_explorer_root_path
        with patch.object(mixin, "_file_explorer_root_candidates", side_effect=AssertionError("unrelated roots queried")):
            with patch.object(mixin, "_file_explorer_root_path", autospec=True, side_effect=original) as root_path:
                listing = self._post("/api/applications/file-explorer/list", {"root_id": "workspace"})
                reading = self._post("/api/applications/file-explorer/read", {"root_id": "workspace", "relative_path": "notes.md"})
                search = self._post("/api/applications/file-explorer/search", {"root_id": "workspace", "query": "notes"})
            self.assertEqual(root_path.call_count, 3)
        self.assertGreater(listing["count"], 1)
        self.assertTrue(reading["readable"])
        self.assertEqual(search["count"], 1)

    def test_known_native_drive_resolves_only_requested_volume(self) -> None:
        from types import SimpleNamespace

        handler = file_routes.ViewportFileExplorerRoutesMixin()
        handler.server = self.server
        with patch.object(file_routes, "os", SimpleNamespace(name="nt")):
            with patch.object(handler, "_file_explorer_fixed_roots", return_value={}):
                with patch.object(file_routes, "_native_windows_drive_candidates", side_effect=AssertionError("inventory queried")):
                    with patch.object(file_routes, "Path", return_value=self.repo) as paths:
                        self.assertEqual(handler._file_explorer_root_path("drive-c"), self.repo.resolve())
                        paths.assert_called_once_with("C:/")
                        for invalid in ("drive-1", "drive-cc", "drive-C", "drive-/"):
                            with self.assertRaises(ValueError):
                                handler._file_explorer_root_path(invalid)
                        self.assertEqual(paths.call_count, 1)

    def test_entry_uses_observed_metadata_without_repeated_stat(self) -> None:
        handler = file_routes.ViewportFileExplorerRoutesMixin()
        handler.server = self.server
        root = self.repo.resolve()
        path = root / "notes.md"
        metadata = path.stat()
        with patch.object(type(path), "stat", side_effect=AssertionError("metadata queried again")):
            # is_symlink uses lstat, which can delegate to stat on pathlib.
            with patch.object(type(path), "is_symlink", return_value=False):
                payload = handler._file_explorer_entry_payload(path, "workspace", root=root, metadata=metadata)
        self.assertEqual(payload["kind"], "file")
        self.assertEqual(payload["bytes"], metadata.st_size)
        self.assertEqual(payload["mtime"], metadata.st_mtime)

    def test_path_mounts_endpoint_defaults_to_local_disabled(self) -> None:
        data = self._get("/api/path-mounts")

        self.assertTrue(data["ok"])
        self.assertEqual(data["path_mode"], "local")
        self.assertFalse(data["enabled"])
        self.assertEqual(data["count"], 0)

    def test_mounted_windows_mode_lists_and_reads_configured_drive(self) -> None:
        mount_tempdir = tempfile.TemporaryDirectory()
        server: ViewportServer | None = None
        thread: threading.Thread | None = None
        try:
            mounted_root = Path(mount_tempdir.name)
            docs = mounted_root / "Users" / FIXTURE_WINDOWS_USER / "Desktop"
            docs.mkdir(parents=True)
            (docs / "notes.txt").write_text("mounted hello\n", encoding="utf-8")
            config = MainComputerConfig(
                workspace=self.repo,
                path_mode="mounted-windows",
                host_os="windows",
                windows_drive_mounts=f"Z={mounted_root}",
            )
            server = ViewportServer(("127.0.0.1", 0), config, verbose=False)
            server.debug_root = self.repo.resolve()
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{server.server_port}"

            mounts = json.loads(urlopen(f"{base}/api/path-mounts", timeout=5).read().decode("utf-8"))
            # Browse metadata must not trigger mount-wide writability probes.
            with patch.object(server.mounted_windows_path_resolver, "roots", side_effect=AssertionError("mount status queried")):
                roots = self._post_to(base, "/api/applications/file-explorer/roots")
                listed = self._post_to(base, "/api/applications/file-explorer/list", {"root_id": "drive-z", "relative_path": FIXTURE_DESKTOP_RELATIVE})
                read = self._post_to(base, "/api/applications/file-explorer/read", {"root_id": "drive-z", "relative_path": FIXTURE_DESKTOP_NOTE_RELATIVE})

            self.assertTrue(mounts["enabled"])
            self.assertEqual(mounts["path_mode"], "mounted-windows")
            self.assertIn("drive-z", {item["id"] for item in roots["roots"]})
            self.assertEqual(listed["relative_path"], FIXTURE_DESKTOP_RELATIVE)
            self.assertEqual(listed["entries"][0]["path_display"], rf"Z:\Users\{FIXTURE_WINDOWS_USER}\Desktop\notes.txt")
            self.assertIn("mounted hello", read["content"])
            self.assertEqual(read["entry"]["path_display"], rf"Z:\Users\{FIXTURE_WINDOWS_USER}\Desktop\notes.txt")
            self.assertTrue(read["entry"]["mounted_windows_drive"])
        finally:
            if server is not None:
                server.shutdown()
                server.server_close()
            if thread is not None:
                thread.join(timeout=5)
            mount_tempdir.cleanup()

    def test_windows_host_drive_root_lists_and_reads_c_drive(self) -> None:
        mount_tempdir = tempfile.TemporaryDirectory()
        server: ViewportServer | None = None
        thread: threading.Thread | None = None
        try:
            host_root = Path(mount_tempdir.name) / "host"
            docs = host_root / "c" / "Users" / FIXTURE_WINDOWS_USER / "Desktop"
            docs.mkdir(parents=True)
            (docs / "notes.txt").write_text("mounted hello\n", encoding="utf-8")
            config = MainComputerConfig(
                workspace=self.repo,
                path_mode="mounted-windows",
                host_os="windows",
                host_drive_root=host_root,
            )
            server = ViewportServer(("127.0.0.1", 0), config, verbose=False)
            server.debug_root = self.repo.resolve()
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{server.server_port}"

            mounts = json.loads(urlopen(f"{base}/api/path-mounts", timeout=5).read().decode("utf-8"))
            roots = self._post_to(base, "/api/applications/file-explorer/roots")
            listed = self._post_to(base, "/api/applications/file-explorer/list", {"root_id": "drive-c", "relative_path": FIXTURE_DESKTOP_RELATIVE})
            read = self._post_to(base, "/api/applications/file-explorer/read", {"root_id": "drive-c", "relative_path": FIXTURE_DESKTOP_NOTE_RELATIVE})

            self.assertTrue(mounts["enabled"])
            self.assertEqual(mounts["path_mode"], "mounted-windows")
            self.assertIn("drive-c", {item["id"] for item in roots["roots"]})
            self.assertEqual(listed["entries"][0]["path_display"], rf"C:\Users\{FIXTURE_WINDOWS_USER}\Desktop\notes.txt")
            self.assertIn("mounted hello", read["content"])
            self.assertEqual(read["entry"]["path_display"], rf"C:\Users\{FIXTURE_WINDOWS_USER}\Desktop\notes.txt")
            self.assertTrue(read["entry"]["mounted_windows_drive"])
        finally:
            if server is not None:
                server.shutdown()
                server.server_close()
            if thread is not None:
                thread.join(timeout=5)
            mount_tempdir.cleanup()


    def test_list_returns_sorted_classified_entries(self) -> None:
        data = self._post("/api/applications/file-explorer/list", {"root_id": "workspace", "relative_path": ""})
        entries = data["entries"]
        names = [entry["name"] for entry in entries]
        app_py = next(entry for entry in entries if entry["name"] == "main_computer")
        markdown = next(entry for entry in entries if entry["name"] == "notes.md")
        csv_entry = next(entry for entry in entries if entry["name"] == "budget.csv")
        game_dir = next(entry for entry in entries if entry["name"] == "game_projects")

        self.assertLess(names.index("a-dir"), names.index("budget.csv"))
        self.assertEqual(app_py["kind"], "directory")
        self.assertTrue(app_py["main_computer_purview"])
        self.assertEqual(markdown["category"], "text")
        self.assertEqual(markdown["suggested_app"], "document")
        self.assertEqual(csv_entry["category"], "spreadsheet")
        self.assertEqual(csv_entry["suggested_app"], "onlyoffice")
        self.assertEqual(game_dir["category"], "game")
        self.assertEqual(game_dir["suggested_app"], "game-editor")

    def test_list_preserves_alias_relative_paths(self) -> None:
        documents = self.repo / "Documents"
        documents.mkdir()
        alias = self.repo / "My Documents"
        # Exercise a real directory alias on both platforms. Windows junctions
        # do not require the symbolic-link privilege or Developer Mode.
        if os.name == "nt":
            import _winapi

            _winapi.CreateJunction(str(documents), str(alias))
        else:
            os.symlink(documents, alias, target_is_directory=True)
        try:
            self.assertTrue(alias.samefile(documents))
            self.assertNotEqual(alias.absolute(), documents.absolute())
            data = self._post("/api/applications/file-explorer/list", {"root_id": "workspace", "relative_path": ""})
            entries_by_name = {entry["name"]: entry for entry in data["entries"]}

            self.assertEqual(entries_by_name["Documents"]["relative_path"], "Documents")
            self.assertEqual(entries_by_name["My Documents"]["relative_path"], "My Documents")
            self.assertEqual(
                len({entries_by_name["Documents"]["relative_path"], entries_by_name["My Documents"]["relative_path"]}),
                2,
            )
        finally:
            # Remove the link itself, never its target or its contents.
            if os.name == "nt":
                alias.rmdir()
            else:
                alias.unlink()

    def test_nested_code_and_game_classification(self) -> None:
        code = self._post("/api/applications/file-explorer/list", {"root_id": "workspace", "relative_path": "main_computer"})
        app_py = next(entry for entry in code["entries"] if entry["name"] == "app.py")
        game = self._post("/api/applications/file-explorer/list", {"root_id": "workspace", "relative_path": "game_projects"})
        project = next(entry for entry in game["entries"] if entry["name"] == "project.json")

        self.assertEqual(app_py["category"], "code")
        self.assertEqual(app_py["suggested_app"], "code-editor")
        self.assertTrue(app_py["main_computer_purview"])
        self.assertEqual(project["category"], "game")
        self.assertEqual(project["suggested_app"], "game-editor")

    def test_read_text_and_refuse_directory_binary_large(self) -> None:
        text = self._post("/api/applications/file-explorer/read", {"root_id": "workspace", "relative_path": "notes.md"})
        binary = self._post("/api/applications/file-explorer/read", {"root_id": "workspace", "relative_path": "binary.bin"})
        large = self._post("/api/applications/file-explorer/read", {"root_id": "workspace", "relative_path": "large.txt"})

        self.assertTrue(text["readable"])
        self.assertIn("# Notes", text["content"])
        self.assertFalse(binary["readable"])
        self.assertIn("binary", binary["reason"])
        self.assertFalse(large["readable"])
        self.assertIn("large", large["reason"])
        self.assertEqual(self._post_error("/api/applications/file-explorer/read", {"root_id": "workspace", "relative_path": "a-dir"}).code, 400)

    def test_traversal_and_absolute_paths_rejected(self) -> None:
        for relative_path in ["../escape.txt", "nested/../../escape.txt", str((self.repo / "notes.md").resolve())]:
            with self.subTest(relative_path=relative_path):
                self.assertEqual(self._post_error("/api/applications/file-explorer/list", {"root_id": "workspace", "relative_path": relative_path}).code, 400)

    def test_search_is_bounded_and_classified(self) -> None:
        data = self._post("/api/applications/file-explorer/search", {"root_id": "workspace", "relative_path": "", "query": "notes", "limit": 10})

        self.assertTrue(data["ok"])
        self.assertEqual(data["count"], 1)
        self.assertEqual(data["results"][0]["name"], "notes.md")
        self.assertEqual(data["results"][0]["category"], "text")


if __name__ == "__main__":
    unittest.main()
