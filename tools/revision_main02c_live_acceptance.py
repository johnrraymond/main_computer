"""Live local Gitea publication planning, no commit or push; canonical API only."""
from tools.revision_main02b_live_acceptance import main

if __name__=='__main__':
    raise SystemExit(main(remote='local-gitea',tranche='REVCTRL-MAIN02C4'))
