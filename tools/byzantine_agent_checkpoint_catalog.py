"""BA05UI02: observable-only catalog for the checkpoint-first smoke head."""
from pathlib import Path
from tools.stable_hub_lab import trust_checkpoints as checkpoints

INITIALIZE = ('python -m tools.stable_hub_lab.run_lab --trust-initialize '
              '"name=mixed-economy;workers=100;history=10000;hostile=20;verified=5;correlation=50;seed=62028421"')


def discover(root: Path) -> dict:
    """Read integrity-checked observable manifests, never evaluator files.

    Catalog is a presentation snapshot. The existing checkpoint adapter must
    revalidate the selected capture when the user starts a campaign.
    """
    entries, rejected, empty = [], [], []
    for path in sorted((Path(root) / 'captures').glob('*')):
        if not path.is_dir() or not checkpoints.CHECKPOINT_ID.fullmatch(path.name):
            continue
        try:
            data = checkpoints._read(Path(root), path.name)
            history, workers = data['history'], data['workers']
            if not isinstance(history, list) or not isinstance(workers, list):
                raise ValueError('Invalid observable structure')
            count = sum(row['verification'] == 'outstanding' for row in history)
            if (data['name'] != path.name.rsplit('--', 1)[0]
                    or data['summary']['outstanding'] != count
                    or data['summary']['historical_requests'] != len(history)
                    or data['summary']['workers'] != len(workers)):
                raise ValueError('Inconsistent observable summary')
            eligible_workers, eligible_history = checkpoints.initial_eligible_population(data)
            if not eligible_history:
                empty.append(path.name)
                continue
            entries.append(dict(id=path.name, name=data['name'], workers=len(eligible_workers),
                                history=len(eligible_history), outstanding=len(eligible_history)))
        except (ValueError, OSError, KeyError, TypeError):
            rejected.append(path.name)
    mixed = [entry['id'] for entry in entries if entry['name'] == 'mixed-economy']
    # Do not choose between competing mixed-economy captures silently.
    default = mixed[0] if len(mixed) == 1 else entries[0]['id'] if not mixed and entries else ''
    return dict(entries=entries, selected=default, rejected=rejected, empty=empty,
                ambiguous=len(mixed)>1, initialize=INITIALIZE)
