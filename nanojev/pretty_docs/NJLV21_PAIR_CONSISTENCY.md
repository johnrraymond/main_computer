# NJLV21 single-worker differential consistency screen

Two local research commands from nanojev with the existing NJLV19 dependencies
and pinned CPU snapshot. Choose a fresh scratch directory for each capture.

    python -u -m tools.nanojev_pair_capture ../runtime/njlv21-capture
    python -u -m tools.nanojev_pair_consistency ../runtime/njlv21-capture

A run creates local raw hidden-state data and a report under runtime/reports.
Treat raw states as sensitive and delete the scratch data when finished.
No production integration or NJLV20 monitor is required.

## Research question

Can the requester distinguish the NJLV19 transferred signal without another
inference? Both original full vocabulary heads must agree. The original
differential score must select the correct class and exceed the greatest
wrong-class validation score. NJLV21 adds two checks.

1. Undo the final normalization gains. At each step compare the two mean
squared lengths. Reject if any absolute difference exceeds four times the
maximum validation difference. RMSNorm epsilon and numerical rounding
prevent assuming exact equality. The factor four is a heuristic.
2. For each position and label, average normalized differences on eight
calibration prompts and normalize again. Compute cosine similarity at each
position. Center it by that position's validation average across labels and
prompts. Reject if its minimum drops below the validation minimum.

Four validation and eight test prompts are disjoint from calibration within
this run. These are prior regression prompts with the same template. One
random four-class direction bank is reused. This is a two-bit classification
experiment. No production secrecy or security estimate follows.

## Screens and limitations

The primary result requires both checks, the original detector, and agreement
of the two full heads. The requester derives tokens directly from both heads.
The offline unmarked trajectory measures preservation only. No separate
claimed text is trusted. Only full 64-token captures are admitted.

The NJLV19 transplant uses an unrelated unmarked response. Single position
substitutions and adjacent swaps use the worker's own output alone. The
other-prompt control assumes an additional paired output under the same
direction is available. It is distinct from the single-request tests.
The results measure token changes, not semantic quality or malicious intent.
The detector receives no requested prompt identity beyond the expected label.
Consequently it cannot discriminate all valid same-label trajectories.
A statistical screen cannot justify automatic penalties.

Timings omit network and calibration. The screen cost excludes the full head
cost which is reported separately. A shared CPU model simulates the two roles.
