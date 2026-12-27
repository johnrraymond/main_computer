from tools.release_full_certify import plan


def test_full_certify_plan_order_and_fatality():
    steps = plan('C:/rc-r15', 'C:/state', 'john r raymond', review_exists=False)
    assert [name for name, _, _ in steps] == [
        'capture', 'preflight', 'installer', 'certify', 'bind', 'attest', 'final-certify']
    fatal = {name: flag for name, _, flag in steps}
    assert fatal['certify'] is False and fatal['final-certify'] is False
    assert all(fatal[name] for name in ('capture', 'preflight', 'installer', 'bind', 'attest'))
    attest = dict((name, cmd) for name, cmd, _ in steps)['attest']
    assert '--attest-review' in attest and 'john r raymond' in attest


def test_full_certify_skips_bind_when_review_exists():
    steps = plan('C:/rc-r15', 'C:/state', 'john', review_exists=True)
    assert 'bind' not in [name for name, _, _ in steps]


def test_full_certify_skips_capture_when_candidate_exists():
    steps = plan('C:/rc-r15', 'C:/state', 'john', review_exists=False, candidate_exists=True)
    assert [name for name, _, _ in steps][0] == 'preflight'


def test_authorized_categories_only_in_certify_steps():
    steps = plan('C:/rc', 'C:/state', 'john', review_exists=False,
                 authorized_categories=('paid-work',))
    by_name = {name: cmd for name, cmd, _ in steps}
    assert '--authorize-proof-category' in by_name['certify']
    assert '--authorize-proof-category' in by_name['final-certify']
    assert '--authorize-proof-category' not in by_name['bind']
    assert '--authorize-proof-category' not in by_name['attest']
