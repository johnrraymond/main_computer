"""Independent NPC review of observation-based institutional finalists.
Uses the SC20A exact bounded preference adapter; no new learned faculty.
"""
from tools import space_captain_preferences as S


def review(detail, caps, individual, proposed):
    """Choose a strictly preferred alternative within the eligible frontier.
    Anchor on the actual institutional proposal (including any neural selection).
    The institutional gap is diagnostic, not a second veto constraint.
    This is experimental personal preference authority, not a new forecast.
    """
    from fractions import Fraction
    eligible = detail['eligibleFinalists']
    safe = detail.get('securityEligible')
    if proposed not in eligible or (safe is not None and not set(eligible) <= set(safe)):
        raise ValueError('NPC_CAPTAIN_FRONTIER_DRIFT')
    bias = individual['biasShard']; S.weights(bias)
    base = detail['scores']
    rows = []
    chosen = proposed
    if len(eligible)>1:
        by = {f['index']:f for f in detail['finalists']}
        ref = S.quantized(by[proposed]['paths'], caps)
        for i in sorted(eligible):
            forecast=S.quantized(by[i]['paths'], caps)
            delta = S.MAX_OFFSET * S.preference(forecast, ref, bias)
            # An independent captain must positively prefer a substitution.
            # Institutional eligibility and security constrain authority; the
            # institution does not get a second vote through its score.
            gap = max(0., base[proposed]-base[i])
            rows.append(dict(index=i, forecast=forecast, preferenceOffset=str(delta), opportunityCost=gap,
                             net=float(delta)))
        best = max(rows, key=lambda r:(Fraction(r['preferenceOffset']), -r['index']))
        if Fraction(best['preferenceOffset'])>0: chosen=best['index']
    return dict(proposedIndex=proposed, chosenIndex=chosen, rows=rows,
                referenceForecast=ref if len(eligible)>1 else None,biasShard=bias,
                preferenceId=individual['biasId'], generationId=individual['generationId'],
                source='SC20A exact bounded individual preference', maxOffset=str(S.MAX_OFFSET))
