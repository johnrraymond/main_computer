import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class ExportMainComputerTestTests(unittest.TestCase):
    def test_nanojev_research_tree_is_separate_from_main_but_runtime_service_is_retained(self) -> None:
        script = (ROOT / "export-main-computer-test.ps1").read_text(encoding="utf-8")
        main_items = script.split("$mainExportItems = @(", 1)[1].split("\n)", 1)[0]
        game_items = script.split("$gameExportItems = @(", 1)[1].split("\n)", 1)[0]
        nanojev_items = script.split("$nanojevExportItems = @(", 1)[1].split("\n)", 1)[0]
        self.assertNotIn('"nanojev"', main_items)
        self.assertNotIn('"nanojev"', game_items)
        self.assertIn('"nanojev"', nanojev_items)
        self.assertIn('"docker-compose.nanojev.yml"', main_items)
        self.assertIn('"docker"', main_items)
        self.assertIn('"tools"', main_items)
        self.assertIn('"scripts"', main_items)
        self.assertIn('"tests"', main_items)

        policy = script.split("function Test-NanoJevExportPathAllowed {", 1)[1].split(
            "function Test-RepoPathAllowed {", 1
        )[0]
        self.assertIn('$repoPath -eq "nanojev"', policy)
        self.assertIn('$repoPath.StartsWith("nanojev/"', policy)
        self.assertIn('if ($ComponentName -eq "nanojev")', policy)
        self.assertIn('return $inNanoJevTree', policy)
        self.assertIn('if ($inNanoJevTree)', policy)
        self.assertIn("$retainedNanoJevToolPaths -contains $repoPath", policy)
        self.assertIn("$retainedNanoJevTestPaths -contains $repoPath", policy)
        self.assertIn("$excludedNanoJevResearchToolPaths -contains $repoPath", policy)
        for subdir in ("tools/", "tests/", "scripts/", "pretty_docs/"):
            self.assertIn(f'"{subdir}"', policy)

        copy_policy = script.split("function Test-RepoPathAllowed {", 1)[1].split(
            "function Copy-ExportFile {", 1
        )[0]
        stage_policy = script.split("function Assert-CleanExportStage {", 1)[1].split(
            "$sourceFull =", 1
        )[0]
        self.assertIn("Test-NanoJevExportPathAllowed -RepoPath $repoPath", copy_policy)
        self.assertIn("Test-NanoJevExportPathAllowed -RepoPath $repoPath", stage_policy)
        self.assertIn("-ComponentName $ComponentName", copy_policy)
        self.assertIn("-ComponentName $ComponentName", stage_policy)

        # The running service and Docker build still have their required sources.
        for filename in (
            "tools/nanojev_image_bootstrap.py",
            "tools/nanojev_lifecycle_service.py",
            "tools/nanojev_hub_request.py",
            "tools/nanojev_objective_api.py",
            "tools/nanojev_three_backbone_clef_sized_live_train_smoke.py",
            "tools/nanojev_three_backbone_clef_sized_live_train.py",
            "tools/nanojev_three_backbone_clef_tinystories_structured_supervision_train.py",
            "docker/nanojev/Dockerfile",
            "docker/nanojev/clef_service.py",
            "docker/nanojev/entrypoint.py",
        ):
            self.assertTrue((ROOT / filename).is_file(), filename)
            if filename.startswith("tools/"):
                self.assertIn(f'"{filename}"', script)

    def test_nanojev_is_third_component_with_independent_follow_and_rehome(self) -> None:
        script = (ROOT / "export-main-computer-test.ps1").read_text(encoding="utf-8")
        self.assertIn('$nanojevExportItems = @(\n  "nanojev"\n)', script)
        self.assertIn('@($nanojevExportItems)', script)
        self.assertIn('return "nanojev"', script)
        self.assertIn('-ComponentName "nanojev"', script)
        self.assertIn('-Items $nanojevExportItems', script)
        self.assertIn('("{0}-nanojev" -f $ProjectName)', script)
        self.assertIn('Invoke-ExportSnapshot -ExportMain -ExportGame -ExportNanoJev', script)
        self.assertIn('if ($eventComponents -contains "nanojev")', script)
        self.assertIn('$pendingNanoJevExport = $true', script)
        self.assertIn('-ExportNanoJev:$pendingNanoJevExport', script)
        self.assertIn('$pendingMainExport -or $pendingGameExport -or $pendingNanoJevExport', script)
        self.assertIn('nanojev/** => nanojev', script)
        self.assertIn('Expand-Archive -LiteralPath $nanojevResult.ZipPath', script)
        self.assertIn('Join-Path $installerReHomeRepoRoot "nanojev"', script)
        self.assertIn('Assert-CleanExportStage -StageRoot $stageRoot -ComponentName $ComponentName', script)
        self.assertIn('-RepoPath $repoPath -IsDirectory:$isDirectory -ComponentName $component', script)
        self.assertIn('-RepoPath $childRepoPath -IsDirectory:$child.PSIsContainer -ComponentName $ComponentName', script)
        self.assertIn('-RepoPath $relativePath -IsDirectory:$item.PSIsContainer -ComponentName $ComponentName', script)

    def test_export_script_includes_pretty_docs_and_excludes_generated_files(self) -> None:
        script = (ROOT / "export-main-computer-test.ps1").read_text(encoding="utf-8")

        self.assertIn('"pretty_docs"', script)
        self.assertIn('"game_projects"', script)
        self.assertIn('"__pycache__"', script)
        self.assertIn('".pyc"', script)
        self.assertIn('".tmp"', script)
        self.assertIn('".bak"', script)
        self.assertIn('"main_computer"', script)
        self.assertIn('"tests"', script)
        self.assertIn('"new_patch.py"', script)
        self.assertIn('"export-main-computer-test.ps1"', script)
        self.assertIn('"mother_mutate_harness.py"', script)
        self.assertIn('"fdb_mutate_harness.py"', script)
        self.assertTrue((ROOT / "fdb_mutate_harness.py").exists())
        self.assertIn('"hub_mutate_harness.py"', script)
        self.assertTrue((ROOT / "hub_mutate_harness.py").exists())
        for hub_doc in (
            "hub.md",
            "hub-o.md",
            "hub-o-f.md",
            "hub-o-f-m.md",
            "hub-fdb.md",
            "hub-fdb-o.md",
            "hub-fdb-o-f.md",
            "hub-fdb-o-f-m.md",
            "hub-chain.md",
            "hub-chain-o.md",
            "hub-chain-o-f.md",
            "hub-chain-o-f-m.md",
        ):
            self.assertNotIn(f'  "{hub_doc}",', script)
            self.assertTrue((ROOT / "pretty_docs" / hub_doc).exists())
        for family in ("mother", "fdb", "hub", "hub-fdb", "hub-chain"):
            for suffix in ("", "-o", "-o-f", "-o-f-m"):
                document = f"{family}{suffix}.md"
                self.assertNotIn(f'  "{document}",', script)
                self.assertTrue((ROOT / "pretty_docs" / document).is_file())
        self.assertFalse((ROOT / "mother.md").exists())
        self.assertFalse((ROOT / "hub.md").exists())
        self.assertFalse((ROOT / "fdb.md").exists())
        self.assertIn('"prod-command.py"', script)
        self.assertIn('"docker-compose.onlyoffice.yml"', script)
        self.assertIn('"docker-compose.applications.yml"', script)
        self.assertIn('"docker-compose.gitea.yml"', script)
        self.assertIn('"deploy/coolify/local-docker"', script)
        self.assertIn('"proto-dev"', script)
        self.assertIn('"tools"', script)
        self.assertTrue((ROOT / "tools" / "project_diagnosis.py").exists())
        self.assertTrue((ROOT / "tools" / "release_diagnosis.py").exists())
        self.assertTrue((ROOT / "tools" / "executor_diagnosis.py").exists())
        self.assertTrue((ROOT / "tools" / "ollama_prompt_space_tester.py").exists())
        self.assertIn('"dev-chain-wallet-smoke-guide.py"', script)
        self.assertIn('"release_reports"', script)



    def test_export_includes_required_seh_sources_without_widening_directory(self) -> None:
        script = (ROOT / "export-main-computer-test.ps1").read_text(encoding="utf-8")
        self.assertIn('"deploy/seh/Dockerfile"', script)
        self.assertIn('"deploy/seh/target.example.json"', script)
        self.assertNotIn('  "deploy/seh",', script)
        self.assertIn('Required SEH repository source is missing:', script)
        self.assertIn('Required SEH repository source was omitted from export:', script)

    def test_export_excludes_nested_node_modules_and_rejects_leaked_dependencies(self) -> None:
        script = (ROOT / "export-main-computer-test.ps1").read_text(encoding="utf-8")
        copy_policy = script.split("function Test-RepoPathAllowed {", 1)[1].split(
            "function Copy-ExportFile {", 1
        )[0]
        stage_policy = script.split("function Assert-CleanExportStage {", 1)[1].split(
            "function ", 1
        )[0]
        blocked_names = copy_policy.split("$blockedDirectoryNames = @(", 1)[1].split(")", 1)[0]
        bad_names = stage_policy.split("$badDirectoryNames = @(", 1)[1].split(")", 1)[0]

        self.assertIn('"node_modules"', blocked_names)
        self.assertIn('"node_modules"', bad_names)
        self.assertIn('if ($blockedDirectoryNames -contains $part)', copy_policy)
        self.assertIn('if ($badDirectoryNames -contains $part)', stage_policy)
        self.assertIn('Copy-ExportDirectoryPruned', script)
        self.assertIn('Assert-CleanExportStage -StageRoot $stageRoot', script)
        # Preserve test implementation and npm dependency manifests; exclude only installed contents.
        self.assertNotIn('"package.json"', blocked_names)
        self.assertNotIn('"package-lock.json"', blocked_names)


    def test_export_script_includes_versioned_runtime_websites_without_unblocking_all_runtime(self) -> None:
        script = (ROOT / "export-main-computer-test.ps1").read_text(encoding="utf-8")

        self.assertIn('"runtime/websites/hub-site"', script)
        self.assertIn('"runtime/websites/hub-site/"', script)
        self.assertIn('"runtime/websites/johnrraymond"', script)
        self.assertIn('"runtime/websites/johnrraymond/"', script)
        self.assertIn('"runtime/"', script)
        self.assertIn('$allowedGeneratedPrefixes', script)
        self.assertIn('$isAllowedGeneratedPrefixPath', script)
        self.assertIn('-and -not $isAllowedGeneratedPrefixPath', script)


    def test_export_script_blocks_generated_local_platform_compose_outputs(self) -> None:
        script = (ROOT / "export-main-computer-test.ps1").read_text(encoding="utf-8")

        self.assertIn('"deploy/local-platform/generated/docker-compose.websites.yml"', script)
        self.assertIn('"deploy/local-platform/generated/"', script)
        self.assertIn('"/.main-computer/local-platform/docker-compose.yml"', script)
        self.assertIn('$blockedGeneratedExactPaths', script)
        self.assertIn('$blockedGeneratedPrefixes', script)
        self.assertIn('$blockedGeneratedSuffixes', script)


    def test_gitignore_preserves_versioned_runtime_websites_but_ignores_generated_compose_outputs(self) -> None:
        gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")

        self.assertIn("!runtime/websites/hub-site/**", gitignore)
        self.assertIn("!runtime/websites/johnrraymond/**", gitignore)
        self.assertIn("deploy/local-platform/generated/", gitignore)
        self.assertIn("runtime/websites/*/.main-computer/local-platform/docker-compose.yml", gitignore)


    def test_export_script_includes_neutral_hub_topology_fixtures(self) -> None:
        script = (ROOT / "export-main-computer-test.ps1").read_text(encoding="utf-8")
        gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")

        self.assertIn('"deploy/hub-topology"', script)
        old_topology_dir = "deploy/" + "stable-hub-lab"
        self.assertNotIn(old_topology_dir, script)
        self.assertIn("!deploy/hub-topology/", gitignore)
        self.assertIn("!deploy/hub-topology/*.json", gitignore)
        self.assertTrue((ROOT / "deploy" / "hub-topology" / "dev-topology.json").exists())
        self.assertTrue((ROOT / "deploy" / "hub-topology" / "smoke-topology.json").exists())
        self.assertTrue((ROOT / "deploy" / "hub-topology" / "test-topology.json").exists())



    def test_export_script_includes_network_deployment_latest_manifests_without_unblocking_all_runtime(self) -> None:
        script = (ROOT / "export-main-computer-test.ps1").read_text(encoding="utf-8")

        self.assertIn('"runtime/deployments/dev/latest.json"', script)
        self.assertIn('"runtime/deployments/dev/latest.json"', script)
        self.assertIn('"runtime/deployments/test/latest.json"', script)
        self.assertIn('"runtime/deployments/testnet/latest.json"', script)
        self.assertIn('"runtime/deployments/mainnet/latest.json"', script)
        self.assertIn('"runtime/deployments"', script)
        self.assertIn('"runtime/deployments/mainnet"', script)
        self.assertIn('"runtime/"', script)
        self.assertIn('$allowedGeneratedExactPaths', script)
        self.assertIn('$allowedGeneratedParentDirs', script)
        self.assertIn('-and -not $isAllowedGeneratedPrefixPath', script)

    def test_export_script_prunes_generated_documentation_work_history(self) -> None:
        script = (ROOT / "export-main-computer-test.ps1").read_text(encoding="utf-8")

        self.assertIn('"generated_component_docs/work"', script)
        self.assertIn('"generated_component_docs/archive"', script)
        self.assertIn('"generated_component_docs/work/"', script)
        self.assertIn('"generated_component_docs/archive/"', script)
        self.assertIn('"generated_component_docs/doc-build.json"', script)
        self.assertIn('"generated_component_docs/doc-health.json"', script)
        self.assertIn('"generated_component_docs/graph.json"', script)
        self.assertIn('"tools/documentation/plan-"', script)
        self.assertIn('"contracts/out"', script)
        self.assertIn('"contracts/out/"', script)


    def test_export_script_has_installer_rehome_mode_without_changing_default_archive(self) -> None:
        script = (ROOT / "export-main-computer-test.ps1").read_text(encoding="utf-8")

        self.assertIn("[switch]$InstallerReHome", script)
        self.assertIn('"mcrh"', script)
        self.assertIn('$installerReHomeRunRoot = Join-Path $installerReHomeBaseRoot $nonce', script)
        self.assertIn('$ArchiveRoot = Join-Path $installerReHomeRunRoot "z"', script)
        self.assertIn('$installerReHomeExtractRoot = Join-Path $installerReHomeRunRoot "x"', script)
        self.assertIn('$tempRoot = Join-Path $installerReHomeRunRoot "s"', script)
        self.assertIn(
            'Expand-Archive -LiteralPath $mainResult.ZipPath -DestinationPath $installerReHomeExtractRoot -Force',
            script,
        )
        self.assertIn(
            'Expand-Archive -LiteralPath $gameResult.ZipPath -DestinationPath $installerReHomeExtractRoot -Force',
            script,
        )
        self.assertIn('Write-Output $installerReHomeRepoRoot', script)
        self.assertIn('$ArchiveRoot = Join-Path (Split-Path -Parent $SourceRoot) "archive"', script)


    def test_export_script_installer_rehome_parameter_has_no_alias_collision(self) -> None:
        script = (ROOT / "export-main-computer-test.ps1").read_text(encoding="utf-8")

        match = __import__("re").search(
            r"\[Alias\(([^\)]*)\)\]\s*\[switch\]\$InstallerReHome",
            script,
            __import__("re").S,
        )
        self.assertIsNotNone(match)
        aliases = [value.strip().strip('"\'') for value in match.group(1).split(",")]
        lower_aliases = [value.casefold() for value in aliases]
        self.assertEqual(len(lower_aliases), len(set(lower_aliases)))
        self.assertNotIn("installerrehome", lower_aliases)

    def test_export_script_has_follow_mode_for_quiet_event_based_reexports(self) -> None:
        script = (ROOT / "export-main-computer-test.ps1").read_text(encoding="utf-8")

        self.assertIn('[Alias("f")]', script)
        self.assertIn("[switch]$Follow", script)
        self.assertIn("[int]$FollowCalmSeconds = 4", script)
        self.assertIn("[Parameter(ValueFromRemainingArguments = $true)]", script)
        self.assertIn('$SourceRoot -ieq "--follow"', script)
        self.assertIn("$SourceRoot = $scriptDefaultSourceRoot", script)
        self.assertIn("Unexpected argument for export-main-computer-test.ps1", script)
        self.assertIn("System.IO.FileSystemWatcher", script)
        self.assertIn("Wait-Event -Timeout 1", script)
        self.assertIn("Start-FollowExportLoop", script)
        self.assertIn("Invoke-ExportSnapshot", script)
        self.assertIn("Get-FollowEventComponents", script)
        self.assertIn("[AllowEmptyCollection()]", script)
        self.assertIn("[System.Collections.Generic.List[string]]$RecursiveRoots", script)
        self.assertIn("[System.Collections.Generic.List[System.IO.FileSystemWatcher]]$Watchers", script)
        self.assertIn("[System.Collections.Generic.List[string]]$SubscriptionSourceIdentifiers", script)
        self.assertIn("Unregister-Event -SourceIdentifier $sourceIdentifier", script)
        self.assertNotIn("SubscriptionId", script)
        self.assertIn("detected {0} export input changes; exporting after", script)
        self.assertIn("--follow cannot be combined with -InstallerReHome", script)

    def test_pretty_docs_seed_files_exist(self) -> None:
        index_path = ROOT / "pretty_docs" / "index.json"
        guide_path = ROOT / "pretty_docs" / "main-computer-user-guide.md"

        self.assertTrue(index_path.exists())
        self.assertTrue(guide_path.exists())
        self.assertIn("Main Computer User Guide", guide_path.read_text(encoding="utf-8"))

    def test_game_editor_seed_project_exists(self) -> None:
        project_root = ROOT / "game_projects" / "starter-game"
        webgl_root = ROOT / "game_projects" / "webgl-demo"

        self.assertTrue((project_root / "project.json").exists())
        self.assertTrue((project_root / "assets").exists())
        self.assertTrue((project_root / "scripts").exists())
        self.assertTrue((project_root / "data").exists())
        self.assertTrue((webgl_root / "project.json").exists())
        self.assertTrue((webgl_root / "assets").exists())
        self.assertTrue((webgl_root / "scripts").exists())
        self.assertTrue((webgl_root / "data").exists())
        project = json.loads((webgl_root / "project.json").read_text(encoding="utf-8"))
        self.assertEqual(project["id"], "webgl-demo")
        self.assertEqual(project["name"], "WebGL Demo")
        scene = next(scene for scene in project["scenes"] if scene["id"] == project["activeSceneId"])
        objects = {obj["id"]: obj for obj in scene["objects"]}
        self.assertEqual(len(objects), len(scene["objects"]))
        self.assertEqual(scene["metadata"]["projection"], "shuttle-3d")
        self.assertEqual(scene["metadata"]["controls"]["mode"], "first-person")
        player = objects["hero-sprite"]
        self.assertEqual(player["type"], "sprite-actor")
        self.assertTrue(player["props"]["spawn"])
        self.assertTrue(player["props"]["firstPerson"])
        self.assertTrue(player["props"]["spriteRig"]["layers"])
        for object_id, kind in {
            "forward-viewer": "shuttle-window",
            "lookaround-camera": "shuttle3d-camera",
            "viewport-starfield": "shuttle3d-starfield",
            "mother-ship": "shuttle3d-mother-ship",
            "alien-raider": "shuttle3d-alien-ship",
            "player-phaser": "shuttle3d-phaser",
            "boarding-transporter": "shuttle3d-transporter",
            "player-health-hud": "shuttle3d-health-hud",
        }.items():
            self.assertEqual(objects[object_id]["type"], kind)
        stars = objects["viewport-starfield"]["props"]
        self.assertEqual(stars["distribution"], "camera-centered-sphere")
        self.assertTrue(stars["fixedDistanceFromCamera"])
        self.assertGreater(stars["placeholderCount"], 0)
        self.assertGreater(objects["player-phaser"]["props"]["damage"], 0)
        self.assertIn("pointer-click", objects["player-phaser"]["props"]["fireControls"])
        self.assertGreater(objects["boarding-transporter"]["props"]["maxAlive"], 0)
        particles = [obj for obj in objects.values() if obj["type"] == "particle-emitter"]
        self.assertTrue(particles)
        self.assertTrue(any(obj.get("parentId") for obj in particles))
        for particle in particles:
            self.assertGreater(particle["props"]["particleCount"], 0)
            if particle.get("parentId"):
                self.assertIn(particle["parentId"], objects)
        self.assertFalse(any(obj["type"] == "mesh-actor" for obj in objects.values()))
        self.assertFalse({"player-capsule", "hero-mesh"} & objects.keys())


if __name__ == "__main__":
    unittest.main()
