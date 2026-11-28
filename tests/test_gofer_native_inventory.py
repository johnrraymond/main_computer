"""Regression fixtures derived from live Gofer element/attribute diagnostics."""
import pytest
from main_computer import gofer_service as g

ACCOUNT='acc_probe_ethereal_email'
ADDRESS='probe@ethereal.email'
TEMPLATE='<template id="compose-account-data"></template>'
BUTTON=(f'<button role="option" data-compose-account-item data-account-id="{ACCOUNT}" '
        f'data-account-email="{ADDRESS}" data-account-name="Probe" '
        'data-account-default-identity=""></button>')
CARD=(f'<div data-settings-account-card data-account-id="{ACCOUNT}" '
      f'data-account-email="{ADDRESS}" data-account-deleting="false"></div>')
SIDEBAR=f'<div data-sidebar-account="{ACCOUNT}"></div>'

def fixture(home,settings):
    c=g.Client({'installation':'a'*20,'port':18090})
    calls=[]
    def page(path):
        calls.append(path)
        c.forms=g.Forms((home if path=='/' else settings).encode())
    c.page=page
    return c,calls

def test_live_button_outside_template_and_settings_card_reconcile():
    c,calls=fixture(SIDEBAR+BUTTON+TEMPLATE,CARD+BUTTON+TEMPLATE)
    assert c.sending_accounts()=={ACCOUNT:{'email':ADDRESS,'name':'Probe','default_identity':''}}
    assert calls==['/','/settings/accounts']
    assert c.forms.native_senders[ACCOUNT]['email']==ADDRESS


def test_repeated_identical_compose_buttons_deduplicate():
    c,_=fixture(BUTTON*2+SIDEBAR*2+TEMPLATE,CARD+BUTTON+TEMPLATE)
    assert len(c.sending_accounts())==1


@pytest.mark.parametrize('home,settings',[
    (SIDEBAR+TEMPLATE,CARD+BUTTON+TEMPLATE),
    (BUTTON+TEMPLATE,BUTTON+TEMPLATE),
    (BUTTON+TEMPLATE,CARD.replace(ADDRESS,'wrong@example.test')+BUTTON+TEMPLATE),
    (BUTTON+TEMPLATE,CARD+BUTTON.replace('Probe','Other')+TEMPLATE),
    (BUTTON+TEMPLATE,CARD.replace('false','true')+BUTTON+TEMPLATE),
    (BUTTON+BUTTON.replace(ADDRESS,'wrong@example.test')+TEMPLATE,CARD+BUTTON+TEMPLATE),
    (BUTTON.replace('data-account-default-identity=""','')+TEMPLATE,CARD+BUTTON+TEMPLATE),
    (TEMPLATE,CARD+TEMPLATE),
])
def test_missing_conflicting_or_deleting_evidence_never_grants_sender(home,settings):
    c,_=fixture(home,settings)
    with pytest.raises(g.GoferError,match='GOFER_ACCOUNT_INVENTORY_'): c.sending_accounts()


def test_empty_inventory_is_cross_checked():
    c,calls=fixture(TEMPLATE,TEMPLATE)
    assert c.sending_accounts()=={}
    assert calls==['/','/settings/accounts']


def test_nonempty_default_identity_not_erased():
    button=BUTTON.replace('data-account-default-identity=""','data-account-default-identity="alias-1"')
    c,_=fixture(button+TEMPLATE,CARD+button+TEMPLATE)
    assert c.sending_accounts()[ACCOUNT]['default_identity']=='alias-1'


def test_arbitrary_data_attributes_not_account_authority():
    markup=f'<div data-account-id="{ACCOUNT}" data-account-email="{ADDRESS}"></div>'
    c,_=fixture(markup+TEMPLATE,TEMPLATE)
    assert c.sending_accounts()=={}

# Match the deployed Gofer markup, including the valueless local-card marker.
LOCAL_ID='acc_local_a767dfd1ebce8255b461'
LOCAL_CARD=(f'<div id="account-card-{LOCAL_ID}" data-settings-account-card '
            f'data-local-folders-card data-account-id="{LOCAL_ID}" '
            'data-account-deleting="false"></div>')
LOCAL_SIDEBAR=(f'<div data-sidebar-account="{LOCAL_ID}" data-sidebar-account-provider="local"></div>'
               '<div data-sidebar-account="__unified__"></div>')


def test_live_local_folders_and_external_account_reconcile():
    c,_=fixture(LOCAL_SIDEBAR+SIDEBAR+BUTTON+TEMPLATE,
                LOCAL_CARD+CARD+LOCAL_SIDEBAR+SIDEBAR+BUTTON+TEMPLATE)
    assert c.sending_accounts()=={ACCOUNT:{'email':ADDRESS,'name':'Probe','default_identity':''}}
    parsed=g.Forms((LOCAL_CARD+CARD).encode())
    assert not parsed.settings_invalid and parsed.local_folder_accounts=={LOCAL_ID}
    assert set(parsed.settings_accounts)=={ACCOUNT}


def test_local_folders_only_is_verified_empty_external_inventory():
    c,_=fixture(LOCAL_SIDEBAR+TEMPLATE,LOCAL_CARD+LOCAL_SIDEBAR+TEMPLATE)
    assert c.sending_accounts()=={}


@pytest.mark.parametrize('card',[
    LOCAL_CARD.replace('data-local-folders-card',''),
    LOCAL_CARD.replace('data-account-deleting="false"',''),
    LOCAL_CARD.replace('data-account-deleting="false"','data-account-deleting="maybe"'),
    LOCAL_CARD.replace('data-local-folders-card','data-local-folders-card data-account-email="wrong@example.test"'),
    LOCAL_CARD.replace(LOCAL_ID,ACCOUNT),
])
def test_invalid_or_conflicting_local_card_is_not_exempted(card):
    c,_=fixture(BUTTON+TEMPLATE,card+CARD+BUTTON+TEMPLATE)
    with pytest.raises(g.GoferError,match='GOFER_ACCOUNT_INVENTORY_'): c.sending_accounts()


def test_unobserved_external_sidebar_account_prevents_false_empty():
    c,_=fixture(LOCAL_SIDEBAR+SIDEBAR+TEMPLATE,LOCAL_CARD+LOCAL_SIDEBAR+TEMPLATE)
    with pytest.raises(g.GoferError,match='GOFER_ACCOUNT_INVENTORY_'): c.sending_accounts()
