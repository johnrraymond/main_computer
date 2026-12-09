"""MCA14D: specimen paths are labels, not retired production dependencies."""
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'main_computer/web/applications/scripts'


def test_concern_specimens_have_honest_labels_and_preserve_readiness():
    script = '''
const fs = require('fs');
const vm = require('vm');
globalThis.window = globalThis;
vm.runInThisContext(fs.readFileSync(process.argv[1], 'utf8'));
const core = globalThis.McelConcernCore;
console.log(JSON.stringify({files: core.projectSpecimenFiles(), readiness: core.buildReadinessReport()}));
'''
    result = subprocess.run(['node', '-e', script, str(SCRIPTS / 'mcel-concern-core.js')],
                            check=True, capture_output=True, text=True)
    observed = json.loads(result.stdout)
    specimens = {row['path']: row['text'] for row in observed['files']}
    assert len(specimens) == 7
    for label, token in {
        'specimens/retired/file-explorer.js': 'systemFileExplorerEntryMeta',
        'specimens/retired/terminal.html': 'terminal-xterm',
        'specimens/retired/terminal.js': 'runTerminalCommand',
        'specimens/retired/task-manager.html': 'task-notebook-tabs',
    }.items():
        assert token in specimens[label]
    ready = observed['readiness']
    for key in ('fileBasketDetected', 'resourceBrowserDetected', 'deployPreflightDetected',
                'executionCellDetected', 'tabbedWorkspaceDetected'):
        assert ready[key], key


def test_file_basket_specimen_references_canonical_source():
    current = 'mcel_apps/task-manager/application.js'
    retired = 'main_computer/web/applications/scripts/task-manager.js'
    assert (ROOT / current).is_file()
    for filename in ('mcel-element-acid-test.js', 'mcel-file-basket-controller.js',
                     'mcel-file-basket-model.js', 'mcel-project-concern-workbench.js'):
        source = (SCRIPTS / filename).read_text(encoding='utf-8')
        assert current in source
        assert retired not in source


def test_diagnostic_readiness_preserves_blocked_file_selection():
    script = '''
const fs = require('fs');
const vm = require('vm');
globalThis.window = globalThis;
for (const filename of process.argv.slice(1)) {
  vm.runInThisContext(fs.readFileSync(filename, 'utf8'));
}
console.log(JSON.stringify({model: McelFileBasketModel.buildReadinessReport(), controller: McelFileBasketController.buildReadinessReport()}));
'''
    result = subprocess.run(['node', '-e', script, str(SCRIPTS / 'mcel-file-basket-model.js'),
                             str(SCRIPTS / 'mcel-file-basket-controller.js')],
                            check=True, capture_output=True, text=True)
    observed = json.loads(result.stdout)
    model, controller = observed['model'], observed['controller']
    assert model['ready'] and controller['ready']
    assert model['selectableCount'] == model['blockedCount'] == 2
    assert controller['blockedCommandRejected'] and controller['selectedBlocked'] == 0
