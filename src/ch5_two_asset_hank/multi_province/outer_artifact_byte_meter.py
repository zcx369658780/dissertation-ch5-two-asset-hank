"""Selected external payload byte reservations, never complete runtime coverage.

Counts explicitly routed reads, digests, buffers and JSON/Base64 passes.
Planning, validation, bookkeeping, unrouted copies and native work remain outside
this scope. Synthetic limits are not an applicable Owner decision or budget.
"""
from contextlib import contextmanager
from dataclasses import dataclass, field
import base64
import hashlib
import json
from math import isfinite
import os
from pathlib import Path

from . import outer_counter_replay as counters
from . import outer_runtime_guards as guards

_require=guards._require


def _open_payload(path):return path.open('rb')
def _payload_digest(raw):return hashlib.sha256(raw).hexdigest()
def _buffer_bytes(view,order):return view.tobytes(order=order)
def _json_render(value):return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False)
def _json_utf8_render(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
def _utf8_bytes(text):return text.encode('utf-8')
def _json_parse(raw,hook):return json.loads(raw,object_pairs_hook=hook)
def _ascii_bytes(text):return text.encode('ascii')
def _ascii_text(raw):return raw.decode('ascii')
def _base64_encode(raw):return base64.b64encode(raw)
def _base64_decode(raw):return base64.b64decode(raw,validate=True)


def _json_capacity(value,active=None,depth=0):
    """Planning only: conservative canonical ensure_ascii output capacity.

    Planning/validation/scalar allocations are explicitly outside byte coverage.
    No JSON renderer or text byte materialization is used by this bound.
    """
    _require(depth<=64,'BOUNDED_JSON_DEPTH_REQUIRED');kind=type(value)
    if value is None:return 4
    if kind is bool:return 4 if value else 5
    if kind is int:return max(1,(abs(value).bit_length()*30103+99999)//100000)+(value<0)
    if kind is float:
        _require(isfinite(value),'FINITE_JSON_FLOAT_REQUIRED');return 32
    if kind is str:
        count=2
        for char in value:
            n=ord(char)
            count+=2 if char in '\"\\\b\f\n\r\t' else (6 if n<32 or 126<n<=65535 else (12 if n>65535 else 1))
        return count
    _require(kind in (list,tuple,dict),'EXACT_JSON_DATA_TYPES_REQUIRED')
    active=set() if active is None else active;_require(id(value) not in active,'CYCLIC_JSON_DATA_FORBIDDEN');active.add(id(value))
    try:
        if kind is dict:
            _require(all(type(k) is str for k in value),'JSON_STRING_KEYS_REQUIRED')
            return 2+max(0,len(value)-1)+sum(_json_capacity(k,active,depth+1)+1+_json_capacity(v,active,depth+1) for k,v in value.items())
        return 2+max(0,len(value)-1)+sum(_json_capacity(v,active,depth+1) for v in value)
    finally:active.remove(id(value))


class ArtifactByteMeterStopped(RuntimeError):
    def __init__(self,reason,receipt_json):
        super().__init__(reason);self.receipt_json=receipt_json


@dataclass(frozen=True,init=False)
class ArtifactByteMeter:
    counter: object
    identity: object
    sample_provider: object
    _references: tuple=field(repr=False)
    _identity_json: bytes=field(repr=False)
    _configuration: tuple=field(repr=False)
    _state: dict=field(repr=False)

    def __init__(self,*_args,**_kwargs):raise ValueError('ARTIFACT_BYTE_METER_FACTORY_REQUIRED')

    def _check(self):
        c=self.counter
        _require(self._state['status']=='OPEN' and all(a is b for a,b in
            zip((c,self.identity,self.sample_provider),self._references)), 'BYTE_METER_OBJECT_OR_STATE_CHANGED')
        _require(c._identity is self.identity and c._identity_json==self._identity_json==counters._identity_bytes(self.identity)
            and c._status=='OPEN' and getattr(c,'_artifact_byte_meter_owner',None) is self
            and (c._seed,c._event_limit,tuple(sorted(c._limits.items())))==self._configuration,
            'BYTE_METER_COUNTER_IDENTITY_OR_CONFIGURATION_CHANGED')

    def _sample(self):
        self._check()
        _require(not self._state['sampling'],'BYTE_METER_SAMPLE_REENTRY_FORBIDDEN')
        self._state['sampling']=True
        try:
            sample=self.sample_provider();self._check();return sample
        finally:self._state['sampling']=False

    def snapshot(self):
        return counters._canonical(dict(scope='SELECTED_EXTERNAL_PAYLOAD_BYTE_ACCOUNTING_NOT_RUNTIME_ADMISSION',
            status=self._state['status'],counter_status=self.counter._status,failure=self._state['failure'],declared_counter_identity_sha256=counters._sha(self._identity_json),
            operations=self._state['rows'],reservation_semantics='CAPACITY_RESERVED_BEFORE_WORK_NEVER_REFUNDED',
            coverage=['explicit bounded reads/SHA256/buffer materializations','routed JSON output capacity and codec input byte passes'],
            excluded=['capacity planning/validation/scalar and bookkeeping allocations','unrouted metadata/guard/loader/copies','native subcalls'],
            actual_limits=dict.fromkeys(counters.LIMIT_KEYS),actual_owner_run_decision=None,new_scientific_run_budget=0,
            complete_byte_accounting=False,actual_OS_backend_qualified=False,**dict.fromkeys(counters.FALSE_FLAGS,False)))

    def _stopped(self,error):
        if self._state['status']!='STOPPED':
            self._state.update(status='STOPPED',failure=type(error).__name__+':'+str(error))
        if self.counter._status=='OPEN':
            try:self.counter._stop('ARTIFACT_BYTE_OPERATION_FAILED')
            except counters.CounterReplayStopped:pass
        return ArtifactByteMeterStopped(str(error),self.snapshot())

    @contextmanager
    def guard(self):
        """Close the selected replay if surrounding artifact validation fails."""
        try:self._check();yield self;self._check()
        except ArtifactByteMeterStopped:raise
        except Exception as error:raise self._stopped(error) from error

    def _perform(self,operation,amount,label,action):
        self._check()
        try:
            _require(type(label) is str and 0<len(label)<=128 and '/' not in label and '\\' not in label,
                'SHORT_PAYLOAD_LABEL_REQUIRED')
        except Exception as error:raise self._stopped(error) from error
        row=dict(operation=operation,requested_bytes=amount,reserved_bytes=0,label=label,attempt_sequence=None,
            payload_bytes_observed=None,physically_returned=False,validated=False)
        self._state['rows'].append(row)
        try:
            ticket=self.counter.attempt(operation,identity=self.identity,sample=self._sample(),amount=amount)
            row.update(attempt_sequence=ticket.attempt_sequence,reserved_bytes=amount)
            value=action(row);row['physically_returned']=True
            self._check();self.counter.normal_return(ticket,identity=self.identity,sample=self._sample())
            self.counter.validate_return(ticket,identity=self.identity,sample=self._sample());row['validated']=True
            return value
        except ArtifactByteMeterStopped:raise
        except Exception as error:raise self._stopped(error) from error

    def read_file(self,path,limit,*,label):
        try:
            self._check();path=Path(path)
            _require(path.is_absolute() and '..' not in path.parts and type(limit) is int and limit>=0,
                'EXPLICIT_BOUNDED_PAYLOAD_PATH_REQUIRED')
            before=guards._regular_path(path)
            _require(0<=before.st_size<=limit,'BOUNDED_PAYLOAD_FILE_REQUIRED')
            def read(row):
                with _open_payload(path) as stream:
                    opened=os.fstat(stream.fileno())
                    stamp=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
                    _require(stamp(opened)==stamp(before),'PAYLOAD_OPEN_IDENTITY_CHANGED')
                    raw=stream.read(before.st_size);row['payload_bytes_observed']=len(raw)
                after=guards._regular_path(path)
                _require(stamp(before)==stamp(after) and len(raw)==before.st_size,'PAYLOAD_FILE_CHANGED_DURING_READ')
                return raw
            return self._perform('source_read',before.st_size,label,read)
        except ArtifactByteMeterStopped:raise
        except Exception as error:raise self._stopped(error) from error

    def sha256(self,raw,*,label):
        try:
            _require(type(raw) is bytes,'EXACT_PAYLOAD_BYTES_REQUIRED')
            def digest(row):
                result=_payload_digest(raw);row['payload_bytes_observed']=len(raw);return result
            return self._perform('serialization_digest',len(raw),label,digest)
        except ArtifactByteMeterStopped:raise
        except Exception as error:raise self._stopped(error) from error

    def copy_buffer(self,value,*,order,label):
        """Materialize explicit buffer bytes; this is not peak-memory accounting."""
        try:
            _require(type(order) is str and order in ('A','C','F'),'EXPLICIT_BUFFER_ORDER_REQUIRED')
            view=memoryview(value)
            _require('O' not in view.format,'OBJECT_BUFFER_FORBIDDEN')
            def copy(row):
                raw=_buffer_bytes(view,order)
                _require(type(raw) is bytes,'EXACT_COPIED_BUFFER_BYTES_REQUIRED')
                row['payload_bytes_observed']=len(raw)
                _require(len(raw)==view.nbytes,'BUFFER_MATERIALIZATION_BYTE_COUNT_CHANGED')
                return raw
            return self._perform('array_copy',view.nbytes,label,copy)
        except ArtifactByteMeterStopped:raise
        except Exception as error:raise self._stopped(error) from error

    def _codec(self,value,label,fn):
        """Charge one explicit byte-input pass; result storage is not peak RAM."""
        def action(row):
            result=fn(value);row.update(payload_bytes_observed=len(value),byte_basis='CODEC_INPUT_BYTES')
            if type(result) in (bytes,str):row['result_byte_count']=len(result)
            return result
        return self._perform('serialization_digest',len(value),label,action)

    def json_bytes(self,value,*,label):
        try:
            capacity=_json_capacity(value)
            def render(row):
                _require(_json_capacity(value)<=capacity,'JSON_INPUT_CHANGED_AFTER_RESERVATION')
                text=_json_render(value)
                _require(text.isascii() and len(text)<=capacity,'CANONICAL_JSON_CAPACITY_CHANGED')
                row.update(payload_bytes_observed=len(text),byte_basis='JSON_ASCII_OUTPUT_CAPACITY')
                return text
            text=self._perform('serialization_digest',capacity,label+'.render',render)
            return self._codec(text,label+'.ascii',_ascii_bytes)
        except ArtifactByteMeterStopped:raise
        except Exception as error:raise self._stopped(error) from error

    def json_loads(self,raw,*,label,object_pairs_hook=None):
        try:
            _require(type(raw) is bytes,'EXACT_JSON_BYTES_REQUIRED')
            return self._codec(raw,label,lambda data:_json_parse(data,object_pairs_hook))
        except ArtifactByteMeterStopped:raise
        except Exception as error:raise self._stopped(error) from error

    def json_utf8_bytes(self,value,*,label):
        """Preserve ensure_ascii=False bytes; ASCII capacity bounds UTF8 output.

        Text length planning is unmetered; rendering and byte encoding reserve
        separately. This does not measure Python string storage or peak RAM.
        """
        try:
            capacity=_json_capacity(value)
            def size(text):
                return sum(1 if ord(c)<128 else 2 if ord(c)<2048 else 3 if ord(c)<65536 else 4 for c in text)
            def render(row):
                _require(_json_capacity(value)<=capacity,'JSON_INPUT_CHANGED_AFTER_RESERVATION')
                text=_json_utf8_render(value);observed=size(text)
                _require(observed<=capacity,'CANONICAL_JSON_UTF8_CAPACITY_CHANGED')
                row.update(payload_bytes_observed=observed,byte_basis='JSON_UTF8_OUTPUT_CAPACITY')
                return text
            text=self._perform('serialization_digest',capacity,label+'.render',render);count=size(text)
            def encode(row):
                raw=_utf8_bytes(text)
                _require(len(raw)==count,'JSON_UTF8_BYTE_COUNT_CHANGED')
                row.update(payload_bytes_observed=len(raw),byte_basis='UTF8_OUTPUT_BYTES')
                return raw
            return self._perform('serialization_digest',count,label+'.utf8',encode)
        except ArtifactByteMeterStopped:raise
        except Exception as error:raise self._stopped(error) from error

    def base64_encode(self,raw,*,label):
        try:
            _require(type(raw) is bytes,'EXACT_BASE64_INPUT_BYTES_REQUIRED')
            encoded=self._codec(raw,label+'.encode',_base64_encode)
            return self._codec(encoded,label+'.ascii',_ascii_text)
        except ArtifactByteMeterStopped:raise
        except Exception as error:raise self._stopped(error) from error

    def base64_decode(self,text,*,expected_size,label):
        try:
            _require(type(text) is str and text.isascii() and type(expected_size) is int and expected_size>=0,
                'EXPLICIT_BASE64_TEXT_AND_SIZE_REQUIRED')
            padding=len(text)-len(text.rstrip('='))
            _require(len(text)%4==0 and padding<=2 and 3*(len(text)//4)-padding==expected_size,
                'BASE64_DECODED_CAPACITY_MISMATCH')
            def decode(row):
                encoded=self._codec(text,label+'.ascii',_ascii_bytes)
                raw=self._codec(encoded,label+'.decode',_base64_decode)
                row['payload_bytes_observed']=len(raw)
                _require(len(raw)==expected_size,'DECODED_ARRAY_BYTE_COUNT_CHANGED')
                return raw
            return self._perform('array_copy',expected_size,label,decode)
        except ArtifactByteMeterStopped:raise
        except Exception as error:raise self._stopped(error) from error


def prepare_artifact_byte_meter(counter,identity,*,sample_provider):
    _require(type(counter) is counters._CounterReplay and counter._identity is identity
        and counter._identity_json==counters._identity_bytes(identity) and counter._status=='OPEN'
        and callable(sample_provider),'ORIGINAL_OPEN_COUNTER_AND_EXPLICIT_SAMPLES_REQUIRED')
    _require(counter._active and counter._entries[counter._active[0]]['operation']=='worker', 'ACTIVE_DECLARED_WORKER_REQUIRED')
    _require(getattr(counter,'_artifact_byte_meter_owner',None) is None,'ARTIFACT_BYTE_METER_ALREADY_BOUND')
    result=object.__new__(ArtifactByteMeter)
    values=dict(counter=counter,identity=identity,sample_provider=sample_provider,_references=(counter,identity,sample_provider),
        _identity_json=counter._identity_json,_configuration=(counter._seed,counter._event_limit,tuple(sorted(counter._limits.items()))),
        _state=dict(status='OPEN',failure=None,rows=[],sampling=False))
    for k,v in values.items():object.__setattr__(result,k,v)
    counter._artifact_byte_meter_owner=result
    return result
