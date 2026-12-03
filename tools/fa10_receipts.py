"""Historical event provenance, never a current source or candidate attestation."""
from datetime import datetime, timezone, timedelta
import re


def original_run_valid(row):
    """Keep the original identity and timestamps; require a completed run.

    This checks the provenance envelope, not a signature or the source tree
    from that run. The lane's full semantic validator is still mandatory.
    """
    try:
        run_id = row['run_id']
        start = datetime.fromisoformat(row['started_at'].replace('Z','+00:00'))
        end = datetime.fromisoformat(row['finished_at'].replace('Z','+00:00'))
        return (row['status'] == 'PASS' and row['authorized'] is True
                and re.fullmatch('[0-9a-f]{24}', run_id) is not None
                and re.fullmatch('[0-9a-f]{64}', row['source_fingerprint']) is not None
                and row['state_dir'] == 'runtime/state/mc-slh-two-service-lab-fa09-'+run_id
                and start.tzinfo is not None and end.tzinfo is not None
                and start <= end <= datetime.now(timezone.utc)+timedelta(minutes=2)
                and not row.get('error_class') and not row.get('cleanup_errors'))
    except (KeyError, TypeError, ValueError, AttributeError):
        return False
