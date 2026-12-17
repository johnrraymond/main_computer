"""Pinned-document verification contract for owned disposable Hub labs only.

This is not a general RAG or neural inference adjudicator. No arbitrary corpus, filesystem paths, shell code or client-provided answer keys
are admitted. The optional guide-command mode returns a bounded operation.
"""
from __future__ import annotations
import hashlib
import json
from urllib.parse import urlparse

MODEL = 'lab-pinned-document-v1'
OPERATION = 'lab.pinned-document'
COMMAND_MODE = 'guide-command-v1'
DOCUMENTS = {
    'title': 'Harbor Field Guide', 'theme': 'ocean', 'contact': 'Visitor Center',
    'region': 'North Bay', 'catalog': 'Field activities', 'classification': 'coastal',
    'route-coastal': 'Harbor trail', 'route-inland': 'Forest trail',
    'safety-coastal': 'Check tide tables', 'safety-inland': 'Check fire conditions',
    'schedule-coastal': 'Morning low tide', 'schedule-inland': 'Afternoon ridge walk',
    'lodging-coastal': 'Harbor lodge', 'lodging-inland': 'Forest lodge',
    'access-coastal': 'Pier entrance', 'access-inland': 'Trailhead entrance',
    'equipment-coastal': 'Waterproof boots', 'equipment-inland': 'Trail boots',
    'references': 'Visitor center bulletin', 'footer': 'Respect the habitat',
    'publication': 'Ready for review',
}

def encode(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True) + '\n').encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


REVISION = digest(encode({key+'.json': digest(encode({'key':key,'value':value}))
                          for key,value in DOCUMENTS.items()}))


def require_scope(topology):
    if (topology.network.get('network_kind') != 'smoke'
            or topology.network.get('network_key') != 'dev'
            or not topology.cluster_id.startswith('ring0-smoke-')
            or topology.storage.get('backend') != 'foundationdb'
            or any(urlparse(url).hostname not in {'127.0.0.1','localhost','::1'}
                   for hub in topology.hubs for url in (hub.hub_url,hub.public_url))):
        raise ValueError('Pinned-document verification is restricted to disposable local Hub labs')


def query(value):
    if (not isinstance(value,dict) or (set(value) not in ({'step','key','revision'}, {'step','key','revision','mode'}))
            or ('mode' in value and value['mode'] != COMMAND_MODE)
            or type(value['step']) is not int or not 1 <= value['step'] <= 15
            or not isinstance(value['key'],str) or value['key'] not in DOCUMENTS
            or value['revision'] != REVISION):
        raise ValueError('Unqualified pinned-document query')
    return dict(value)


def command_value(key, text):
    """Canonical, non-shell command response. No paths or executable selection."""
    return json.dumps({'argv':['guide-set',key,text]}, sort_keys=True, separators=(',', ':'), ensure_ascii=True)


def reference(value):
    q=query(value);key=q['key'];text=DOCUMENTS[key]
    return {'value':command_value(key,text) if q.get('mode')==COMMAND_MODE else text,
            'document_sha256':digest(encode({'key':key,'value':text}))}


def content(value):
    if (not isinstance(value,dict) or set(value) != {'value','document_sha256'}
            or not isinstance(value['value'],str) or not 0 < len(value['value']) <= 256
            or any(ord(c)<32 for c in value['value'])
            or not isinstance(value['document_sha256'],str) or len(value['document_sha256'])!=64
            or any(c not in '0123456789abcdef' for c in value['document_sha256'])):
        raise ValueError('Unqualified pinned-document answer')
    return encode(value).decode().strip()


def parse_content(text):
    if not isinstance(text,str) or len(text)>2048:
        raise ValueError('Unqualified pinned-document answer')
    value=json.loads(text)
    if content(value)!=text:
        raise ValueError('Noncanonical pinned-document answer')
    return value
