# LRA05A — Fixed documentation Requester result handoff

The local LRA04C review database receives a single fixed pagination documentation
review from operator-supplied Requester exports. The accepted and terminal result
objects must contain matching request and session IDs, the expected status, and
an exact Qwen correction. The correction is independently checked by arithmetic.
The result is held in REVIEW_PENDING until explicitly approved.

Run `python -m tools.lra05a_requester_documentation begin` to create the review and
print the fixed prompt. Submit that prompt once using the existing authorized
Requester interface, then retain its accepted and terminal JSON responses (not
credentials). Use `python -m tools.lra05a_requester_documentation record ACCEPTED_JSON
RESULT_JSON --confirm-fixed-prompt` only after confirming that the fixed prompt was
submitted. The expected receipt layout is based on the existing resident Requester
acceptance code: status, request_id, session_id and result.response.model/content.
Use `python -m tools.lra05a_requester_documentation status` to inspect the review.

This tool does not issue requests, change admission or spending policy, access the
network, or retry work. Export digests provide integrity references, not proof of
Hub provenance. The operator confirms the prompt; the tool cannot independently
bind exported receipts to the original prompt. Actual credit consumption,
authentication, transport and settlement require separate evidence from existing
Requester facilities. The tests use synthetic receipts, not live Hub execution.
