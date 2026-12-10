"""Bounded lexical metadata from pinned historical capture bytes.

Scientific number tokens remain opaque bytes: no float/int conversion, model
imports, arrays, callbacks, filesystem access or producer execution. Only
canonical hashes, byte lengths, structural shape and raw-span identities escape.
"""
from __future__ import annotations
from dataclasses import dataclass
import hashlib
import json
import re

MAX_BYTES=1048576
MAX_DEPTH=64
MAX_TOKENS=16384
MAX_STRING_BYTES=65536
NUMBER=re.compile(rb'-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?')
INTEGER_METADATA=re.compile(rb'[1-9][0-9]*')
WS=b' \t\r\n'


class CaptureMetadataBlocked(ValueError):
    def __init__(self,code):self.code=code;super().__init__(code)


def _require(ok,code):
    if not ok:raise CaptureMetadataBlocked(code)


def _digest(value):
    return type(value) is str and len(value)==64 and all(c in '0123456789abcdef' for c in value)


def _sha(raw):return hashlib.sha256(raw).hexdigest()


@dataclass(frozen=True)
class CapturePin:
    role: str
    sha256: str
    byte_count: int

    def __post_init__(self):
        _require(type(self.role) is str and self.role in ('entry','return') and _digest(self.sha256)
                 and type(self.byte_count) is int and 0<self.byte_count<=MAX_BYTES,'INVALID_CAPTURE_PIN')


@dataclass(frozen=True)
class CaptureSpan:
    start: int
    end: int
    raw_sha256: str


@dataclass(frozen=True,init=False)
class CaptureMetadataSupplement:
    input_capture_pins: tuple[CapturePin,...]
    canonical_argument_sha256: str
    canonical_argument_byte_count: int
    canonical_return_sha256: str
    canonical_return_byte_count: int
    actual_return_shape: tuple[int,...]
    argument_span: CaptureSpan
    return_span: CaptureSpan
    method_id: str
    scope: str
    numeric_values_interpreted: bool
    scientific_function_calls: int
    consumer_ready: bool
    real_execution_enabled: bool
    scientific_acceptance: bool

    def __init__(self,*_args,**_kwargs):raise CaptureMetadataBlocked('CAPTURE_REPORT_FACTORY_REQUIRED')


@dataclass(frozen=True)
class _Node:
    kind: str
    canonical: bytes
    start: int
    end: int
    members: tuple=()
    items: tuple=()


def _string_metadata(node):
    _require(node.kind=='string','INVALID_CAPTURE_ENVELOPE')
    try:value=json.loads(node.canonical.decode('ascii'))
    except (ValueError,UnicodeError) as error:raise CaptureMetadataBlocked('INVALID_CAPTURE_JSON') from error
    _require(type(value) is str and not any(0xD800<=ord(c)<=0xDFFF for c in value),'INVALID_CAPTURE_JSON')
    return value


class _Lexer:
    def __init__(self,raw):self.raw=raw;self.pos=0;self.tokens=0

    def _skip(self):
        while self.pos<len(self.raw) and self.raw[self.pos] in WS:self.pos+=1

    def _tick(self):
        self.tokens+=1
        _require(self.tokens<=MAX_TOKENS,'CAPTURE_RESOURCE_LIMIT')

    def _string(self):
        start=self.pos;self.pos+=1
        while self.pos<len(self.raw):
            _require(self.pos-start<=MAX_STRING_BYTES,'CAPTURE_RESOURCE_LIMIT')
            value=self.raw[self.pos]
            if value==34:
                _require(self.pos-start+1<=MAX_STRING_BYTES,'CAPTURE_RESOURCE_LIMIT')
                self.pos+=1
                return _Node('string',self.raw[start:self.pos],start,self.pos)
            _require(32<=value<128,'INVALID_CAPTURE_JSON')
            if value==92:
                self.pos+=1;_require(self.pos<len(self.raw),'INVALID_CAPTURE_JSON')
                escape=self.raw[self.pos]
                _require(escape in b'"\\/bfnrtu','INVALID_CAPTURE_JSON')
                if escape==117:
                    digits=self.raw[self.pos+1:self.pos+5]
                    _require(len(digits)==4 and all(c in b'0123456789abcdefABCDEF' for c in digits),'INVALID_CAPTURE_JSON')
                    self.pos+=4
            self.pos+=1
        raise CaptureMetadataBlocked('INVALID_CAPTURE_JSON')

    def parse(self):
        node=self._value(0);self._skip()
        _require(self.pos==len(self.raw),'INVALID_CAPTURE_JSON')
        return node

    def _value(self,depth):
        _require(depth<=MAX_DEPTH,'CAPTURE_RESOURCE_LIMIT');self._tick();self._skip()
        _require(self.pos<len(self.raw),'INVALID_CAPTURE_JSON')
        start=self.pos;token=self.raw[self.pos]
        if token==34:return self._string()
        if token==123:
            self.pos+=1;self._skip();rows=[];seen=set()
            if self.pos<len(self.raw) and self.raw[self.pos]==125:self.pos+=1
            else:
                while True:
                    self._skip();_require(self.pos<len(self.raw) and self.raw[self.pos]==34,'INVALID_CAPTURE_JSON')
                    self._tick();key=self._string();name=_string_metadata(key)
                    _require(name not in seen,'DUPLICATE_JSON_KEY');seen.add(name)
                    self._skip();_require(self.pos<len(self.raw) and self.raw[self.pos]==58,'INVALID_CAPTURE_JSON');self.pos+=1
                    value=self._value(depth+1);rows.append((name,key.canonical,value));self._skip()
                    _require(self.pos<len(self.raw),'INVALID_CAPTURE_JSON')
                    marker=self.raw[self.pos];self.pos+=1
                    if marker==125:break
                    _require(marker==44,'INVALID_CAPTURE_JSON')
            ordered=sorted(rows,key=lambda row:row[0])
            canonical=b'{'+b','.join(key+b':'+value.canonical for _,key,value in ordered)+b'}'
            return _Node('object',canonical,start,self.pos,tuple((name,value) for name,_,value in ordered))
        if token==91:
            self.pos+=1;self._skip();items=[]
            if self.pos<len(self.raw) and self.raw[self.pos]==93:self.pos+=1
            else:
                while True:
                    items.append(self._value(depth+1));self._skip();_require(self.pos<len(self.raw),'INVALID_CAPTURE_JSON')
                    marker=self.raw[self.pos];self.pos+=1
                    if marker==93:break
                    _require(marker==44,'INVALID_CAPTURE_JSON')
            return _Node('array',b'['+b','.join(n.canonical for n in items)+b']',start,self.pos,items=tuple(items))
        for literal in (b'true',b'false',b'null'):
            if self.raw.startswith(literal,self.pos):
                self.pos+=len(literal)
                return _Node('literal',literal,start,self.pos)
        number=NUMBER.match(self.raw,self.pos)
        _require(number is not None,'INVALID_CAPTURE_JSON');self.pos=number.end()
        _require(self.pos==len(self.raw) or self.raw[self.pos] in WS+b',]}','INVALID_CAPTURE_JSON')
        return _Node('number',number.group(),start,self.pos)


def _document(raw,pin,role):
    _require(type(raw) is bytes and bool(raw),'INVALID_CAPTURE_JSON')
    _require(len(raw)<=MAX_BYTES,'CAPTURE_RESOURCE_LIMIT')
    _require(type(pin) is CapturePin and pin.role==role,'CAPTURE_ROLE_MISMATCH')
    _require(len(raw)==pin.byte_count and _sha(raw)==pin.sha256,'CAPTURE_PIN_MISMATCH')
    return _Lexer(raw).parse()


def _envelope(node,keys):
    _require(node.kind=='object','INVALID_CAPTURE_ENVELOPE')
    fields=dict(node.members)
    _require(set(fields)==set(keys.split()),'INVALID_CAPTURE_ENVELOPE')
    return fields


def extract_capture_metadata(entry_bytes: bytes,entry_pin: CapturePin,
                             return_bytes: bytes,return_pin: CapturePin,*,
                             argument_sha256: str,return_sha256: str,return_byte_count: int) -> CaptureMetadataSupplement:
    """Inspect opaque token bytes only; expected hashes come from fixed lineage.

    Canonical object keys are sorted. Scientific scalar lexemes are preserved
    verbatim, so spelling/encoder differences fail the old hash instead of being
    numerically decoded or repaired. Raw token trees and values are not returned.
    """
    _require(_digest(argument_sha256) and _digest(return_sha256)
             and type(return_byte_count) is int and return_byte_count>0,'INVALID_CAPTURE_BINDINGS')
    e=_envelope(_document(entry_bytes,entry_pin,'entry'),'arguments canonical_sha256 code_filename_matches code_first_line')
    r=_envelope(_document(return_bytes,return_pin,'return'),'values element_types canonical_sha256')
    _require(e['code_filename_matches'].kind=='literal' and e['code_filename_matches'].canonical==b'true'
             and e['code_first_line'].kind=='number' and INTEGER_METADATA.fullmatch(e['code_first_line'].canonical) is not None,
             'CAPTURE_SOURCE_IDENTITY_MISMATCH')
    arguments=e['arguments'];values=r['values'];types=r['element_types']
    _require(arguments.kind=='object' and _sha(arguments.canonical)==argument_sha256==_string_metadata(e['canonical_sha256']),
             'ARGUMENT_CANONICAL_IDENTITY_MISMATCH')
    _require(values.kind=='array' and bool(values.items) and all(n.kind=='number' for n in values.items),
             'RETURN_CAPTURE_NOT_FLAT_NUMERIC_VECTOR')
    _require(_sha(values.canonical)==return_sha256==_string_metadata(r['canonical_sha256'])
             and len(values.canonical)==return_byte_count,'RETURN_CANONICAL_IDENTITY_MISMATCH')
    _require(types.kind=='array' and len(types.items)==len(values.items)
             and all(n.kind=='string' and bool(_string_metadata(n)) for n in types.items), 'RETURN_SHAPE_METADATA_MISMATCH')
    result=object.__new__(CaptureMetadataSupplement)
    fields={'input_capture_pins':(entry_pin,return_pin),'canonical_argument_sha256':argument_sha256,
        'canonical_argument_byte_count':len(arguments.canonical),'canonical_return_sha256':return_sha256,
        'canonical_return_byte_count':len(values.canonical),'actual_return_shape':(len(values.items),),
        'argument_span':CaptureSpan(arguments.start,arguments.end,_sha(entry_bytes[arguments.start:arguments.end])),
        'return_span':CaptureSpan(values.start,values.end,_sha(return_bytes[values.start:values.end])),
        'method_id':'OPAQUE_JSON_TOKEN_METADATA_V1',
        'scope':'SUPPLEMENTAL_METADATA_FOR_FIXED_SYNTHETIC_OBSERVATION_ONLY_NOT_PRODUCTION_OR_ACCEPTANCE',
        'numeric_values_interpreted':False,'scientific_function_calls':0,'consumer_ready':False,
        'real_execution_enabled':False,'scientific_acceptance':False}
    for key,value in fields.items():object.__setattr__(result,key,value)
    return result
