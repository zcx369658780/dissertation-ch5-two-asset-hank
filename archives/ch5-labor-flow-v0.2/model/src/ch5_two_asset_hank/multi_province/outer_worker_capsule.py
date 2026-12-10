"""Sealed worker bytes and persistent attempt reservation, never run authority.

The inline loader is exercised only on toy bytes in-process in this slice.
No scientific worker, approved grant or globally trusted ledger is provided.
"""
import base64
from contextlib import nullcontext
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import stat

from . import outer_artifact_byte_meter as accounting

FIELDS = {'schema', 'source_b64', 'source_sha256', 'filename', 'argv',
          'execution_sha256', 'source_manifest_sha256', 'record_sha256'}
SCHEMA = 'CH5_WORKER_BYTE_CAPSULE_V1'
CLAIM_FIELDS = {'status', 'declaration_sha256', 'capsule_sha256', 'record_sha256',
                'counter_identity_sha256', 'runtime_admitted', 'scientific_acceptance'}


def require(ok, reason):
    if not ok: raise ValueError(reason)


def sha(raw,*,byte_meter=None):
    return hashlib.sha256(raw).hexdigest() if byte_meter is None else byte_meter.sha256(raw,label='capsule_digest')


def _scope(byte_meter):
    require(byte_meter is None or type(byte_meter) is accounting.ArtifactByteMeter,'EXACT_CAPSULE_BYTE_METER_REQUIRED')
    return nullcontext() if byte_meter is None else byte_meter.guard()


def _context(d,identity):
    require(d['execution_sha256']==identity.execution_sha256
        and d['source_manifest_sha256']==identity.source_manifest_sha256
        and d['record_sha256']==identity.binding_sha256,'CAPSULE_COUNTER_RECORD_CONTEXT_CHANGED')


def _digest(value):
    require(type(value) is str and re.fullmatch('[0-9a-f]{64}', value) is not None, 'EXACT_CAPSULE_DIGEST_REQUIRED')


def _pairs(items):
    result = {}
    for k, v in items:
        require(k not in result, 'DUPLICATE_CAPSULE_KEY'); result[k] = v
    return result


def _canonical(value,byte_meter=None):
    if byte_meter is not None:return byte_meter.json_bytes(value,label='capsule_json')+b'\n'
    return (json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)+'\n').encode()


@dataclass(frozen=True)
class WorkerCapsule:
    raw: bytes
    source: bytes
    metadata_json: bytes


def decode_worker_capsule(raw, expected_sha256,*,byte_meter=None):
    with _scope(byte_meter):
        _digest(expected_sha256)
        require(type(raw) is bytes and 0 < len(raw) <= 2*1024*1024 and sha(raw,byte_meter=byte_meter) == expected_sha256, 'WORKER_CAPSULE_BYTES_CHANGED')
        d = json.loads(raw, object_pairs_hook=_pairs) if byte_meter is None else byte_meter.json_loads(raw,label='capsule_parse',object_pairs_hook=_pairs)
        require(type(d) is dict and set(d) == FIELDS and d['schema'] == SCHEMA, 'EXACT_WORKER_CAPSULE_SCHEMA_REQUIRED')
        require(type(d['filename']) is str and len(d['filename']) <= 128
                and re.fullmatch('[A-Za-z_][A-Za-z0-9_]*[.]py', d['filename']) is not None, 'LOGICAL_CAPSULE_FILENAME_REQUIRED')
        require(type(d['argv']) is list and len(d['argv']) <= 32
                and all(type(a) is str and len(a) <= 4096 and '\0' not in a for a in d['argv']), 'EXACT_CAPSULE_ARGV_REQUIRED')
        for key in ('source_sha256', 'execution_sha256', 'source_manifest_sha256', 'record_sha256'): _digest(d[key])
        require(type(d['source_b64']) is str, 'EXACT_CAPSULE_SOURCE_ENCODING_REQUIRED')
        if byte_meter is None:source = base64.b64decode(d['source_b64'].encode('ascii'), validate=True)
        else:
            _context(d,byte_meter.identity)
            text=d['source_b64'];size=3*(len(text)//4)-(len(text)-len(text.rstrip('=')))
            require(0<size<=1024*1024,'BOUNDED_RAW_WORKER_BYTES_REQUIRED')
            source=byte_meter.base64_decode(text,expected_size=size,label='capsule_decode')
        require(0 < len(source) <= 1024*1024 and sha(source,byte_meter=byte_meter) == d['source_sha256'], 'CAPSULE_SOURCE_DIGEST_CHANGED')
        return WorkerCapsule(raw, source, _canonical({k:v for k,v in d.items() if k != 'source_b64'},byte_meter=byte_meter))


def encode_worker_capsule(source, *, filename, argv, execution_sha256, source_manifest_sha256, record_sha256,byte_meter=None):
    with _scope(byte_meter):
        require(type(source) is bytes and 0 < len(source) <= 1024*1024, 'BOUNDED_RAW_WORKER_BYTES_REQUIRED')
        if byte_meter is not None:_context(dict(execution_sha256=execution_sha256,
            source_manifest_sha256=source_manifest_sha256,record_sha256=record_sha256),byte_meter.identity)
        text=base64.b64encode(source).decode('ascii') if byte_meter is None else byte_meter.base64_encode(source,label='capsule_base64')
        raw = _canonical(dict(schema=SCHEMA, source_b64=text,
            source_sha256=sha(source,byte_meter=byte_meter), filename=filename, argv=argv, execution_sha256=execution_sha256,
            source_manifest_sha256=source_manifest_sha256, record_sha256=record_sha256),byte_meter=byte_meter)
        decode_worker_capsule(raw, sha(raw,byte_meter=byte_meter),byte_meter=byte_meter)
        return raw


def _parent(path):
    path = Path(path)
    require(path.is_absolute() and '..' not in path.parts, 'EXACT_CAPSULE_OUTPUT_PATH_REQUIRED')
    for p in (*reversed(path.parent.parents), path.parent):
        info = p.lstat()
        require(not stat.S_ISLNK(info.st_mode) and not getattr(info, 'st_file_attributes', 0) & 0x400,
                'CAPSULE_REPARSE_OUTPUT_DENIED')
    return path


def _write_new(path, raw):
    path = _parent(path)
    with path.open('xb') as stream:
        stream.write(raw); stream.flush(); os.fsync(stream.fileno())
    return sha(raw)


def save_worker_capsule(path, raw, expected_sha256):
    decode_worker_capsule(raw, expected_sha256)
    return _write_new(path, raw)


def reserve_capsule_attempt(path, *, declaration_sha256, capsule_sha256, record_sha256, counter_identity_sha256,output_budget=None):
    """Exclusive reservation in this exact ledger path, not an approved grant.

    Existing/partial records stay consumed. Cross-ledger/global authority and
    a durable Owner-issued scientific decision are outside this primitive.
    """
    for value in (declaration_sha256, capsule_sha256, record_sha256, counter_identity_sha256): _digest(value)
    require(Path(path).name == record_sha256+'.attempt.json', 'SAME_RECORD_ATTEMPT_FILENAME_REQUIRED')
    raw = _canonical(dict(status='ATTEMPT_RESERVED_NOT_RUN_AUTHORITY', declaration_sha256=declaration_sha256,
        capsule_sha256=capsule_sha256, record_sha256=record_sha256, counter_identity_sha256=counter_identity_sha256,
        runtime_admitted=False, scientific_acceptance=False))
    if output_budget is None:return _write_new(path, raw)
    from .outer_first_return_output_budget import FirstReturnOutputBudget
    require(type(output_budget) is FirstReturnOutputBudget and output_budget.actor=='parent'
        and output_budget.check()['roles']['capsule_attempt']['path']==str(path),
        'EXACT_PARENT_CAPSULE_OUTPUT_BUDGET_REQUIRED')
    return output_budget.write('capsule_attempt',raw)


def check_context(capsule, identity,*,byte_meter=None):
    with _scope(byte_meter):
        if byte_meter is not None:require(byte_meter.identity is identity,'ORIGINAL_CAPSULE_COUNTER_IDENTITY_REQUIRED')
        d = json.loads(capsule.metadata_json) if byte_meter is None else byte_meter.json_loads(capsule.metadata_json,label='capsule_context_parse')
        require(d['execution_sha256'] == identity.execution_sha256
                and d['source_manifest_sha256'] == identity.source_manifest_sha256
                and d['record_sha256'] == identity.binding_sha256, 'CAPSULE_COUNTER_RECORD_CONTEXT_CHANGED')


# Self-contained stdlib bootstrap: the source compiled below is the very bytes
# decoded from the externally pinned capsule, never a reopened worker path.
BOOTSTRAP_SOURCE = r'''import base64,hashlib,json,re,sys
def _need(ok,reason):
 if not ok:raise ValueError(reason)
def _pairs(items):
 d={}
 for k,v in items:
  _need(k not in d,'DUPLICATE_CAPSULE_KEY');d[k]=v
 return d
def _read(path,pin):
 _need(type(pin) is str and re.fullmatch('[0-9a-f]{64}',pin) is not None,'EXACT_CAPSULE_DIGEST_REQUIRED')
 with open(path,'rb') as f:raw=f.read(2097153)
 _need(0<len(raw)<=2097152 and hashlib.sha256(raw).hexdigest()==pin,'PINNED_CAPSULE_OR_ATTEMPT_CHANGED')
 return json.loads(raw,object_pairs_hook=_pairs)
_need(len(sys.argv)==5,'EXPLICIT_CAPSULE_BOOTSTRAP_ARGS_REQUIRED')
_capsule=_read(sys.argv[1],sys.argv[2]);_claim=_read(sys.argv[3],sys.argv[4])
_need(type(_capsule) is dict and set(_capsule)=={'schema','source_b64','source_sha256','filename','argv','execution_sha256','source_manifest_sha256','record_sha256'} and _capsule['schema']=='CH5_WORKER_BYTE_CAPSULE_V1','EXACT_WORKER_CAPSULE_SCHEMA_REQUIRED')
_need(type(_claim) is dict and set(_claim)=={'status','declaration_sha256','capsule_sha256','record_sha256','counter_identity_sha256','runtime_admitted','scientific_acceptance'} and _claim['status']=='ATTEMPT_RESERVED_NOT_RUN_AUTHORITY' and _claim['runtime_admitted'] is False and _claim['scientific_acceptance'] is False,'EXACT_ATTEMPT_RESERVATION_REQUIRED')
for _k in ('source_sha256','execution_sha256','source_manifest_sha256','record_sha256'):
 _need(type(_capsule[_k]) is str and re.fullmatch('[0-9a-f]{64}',_capsule[_k]) is not None,'EXACT_CAPSULE_DIGEST_REQUIRED')
for _k in ('declaration_sha256','capsule_sha256','record_sha256','counter_identity_sha256'):
 _need(type(_claim[_k]) is str and re.fullmatch('[0-9a-f]{64}',_claim[_k]) is not None,'EXACT_ATTEMPT_DIGEST_REQUIRED')
_need(_claim['capsule_sha256']==sys.argv[2] and _claim['record_sha256']==_capsule['record_sha256'],'CAPSULE_ATTEMPT_RECORD_CHANGED')
_filename=_capsule['filename'];_argv=_capsule['argv']
_need(type(_filename) is str and len(_filename)<=128 and re.fullmatch('[A-Za-z_][A-Za-z0-9_]*[.]py',_filename) is not None,'LOGICAL_CAPSULE_FILENAME_REQUIRED')
_need(type(_argv) is list and len(_argv)<=32 and all(type(a) is str and len(a)<=4096 and chr(0) not in a for a in _argv),'EXACT_CAPSULE_ARGV_REQUIRED')
_need(type(_capsule['source_b64']) is str,'EXACT_CAPSULE_SOURCE_ENCODING_REQUIRED')
_source=base64.b64decode(_capsule['source_b64'].encode('ascii'),validate=True)
_need(0<len(_source)<=1048576 and hashlib.sha256(_source).hexdigest()==_capsule['source_sha256'],'CAPSULE_SOURCE_DIGEST_CHANGED')
sys.argv=[_filename,*_argv]
_namespace={'__name__':'__main__','__file__':_filename,'__package__':None,'__spec__':None}
exec(compile(_source,_filename,'exec',dont_inherit=True,optimize=0),_namespace)
'''
