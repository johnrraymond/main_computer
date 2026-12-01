"""Real canonical browser writes, exact receipts and stale/approval refusal."""
from tools.mcel_code_editor_real_write_acceptance import run


def test_code_editor_real_write_receipt_and_stale_save_refusal():
    report = run()
    assert report["status"] == "PASS_ISOLATED_REAL_FILES"
    assert set(report["checks"]) == {"canonical-mounted", "real-open", "cancel-save", "real-save", "save-receipt", "stale-save-refused", "reopen-current", "prepare-nonmutating", "unapproved-no-write", "server-refuses-unapproved", "real-reviewed-apply", "review-receipt", "no-page-errors"}
    assert report["promotionEligible"] is False
