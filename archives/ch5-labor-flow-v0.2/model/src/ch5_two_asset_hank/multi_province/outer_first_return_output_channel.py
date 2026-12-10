"""Bounded, sequenced output broker protocol; no OS transport or run authority.

MACs bind bytes to a configured channel key, not to an Owner or OS peer. The
key/record must eventually arrive through a protected, independently admitted
transport. Offline callers supply synthetic keys and in-memory exchanges only.
Neither endpoint creates a ledger, consumes scientific inputs or opens a backend.
"""
import base64
import hashlib
import hmac
import json
import re


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def _json(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            _require(key not in result, 'DUPLICATE_CHANNEL_KEY')
            result[key] = value
        return result
    def constant(value):
        raise ValueError('NONFINITE_CHANNEL_JSON')
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=constant)


def _digest(value):
    return type(value) is str and re.fullmatch('[0-9a-f]{64}', value) is not None


def _key(method):
    function = getattr(method, '__func__', method)
    return getattr(method, '__self__', None), function, getattr(function, '__code__', None)


def _same_method(method, original):
    return all(a is b for a, b in zip(_key(method), original))


def _data(raw):
    return dict(data_b64=base64.b64encode(raw).decode('ascii'), sha256=_sha(raw))


def _decode(value, cap):
    _require(type(value) is dict and set(value) == {'data_b64', 'sha256'}
             and type(value['data_b64']) is str and len(value['data_b64']) <= 4 * ((cap + 2) // 3)
             and _digest(value['sha256']), 'BOUNDED_CHANNEL_DATA_REQUIRED')
    raw = base64.b64decode(value['data_b64'], validate=True)
    _require(len(raw) <= cap and _sha(raw) == value['sha256'], 'CHANNEL_PAYLOAD_CHANGED')
    return raw


HANDOFF_BYTES = ('parent_context_raw', 'contract_raw', 'decision_raw', 'allocation_raw', 'fixed_attempt_raw', 'capsule_attempt_raw')
HANDOFF_FIELDS = {'schema', 'context_sha256', 'bootstrap_read_reserved', 'bootstrap_read_returned',
                  'parent_authenticated', 'runtime_admitted', 'scientific_acceptance', *HANDOFF_BYTES}


def _check_handoff(value):
    _require(type(value) is dict and set(value) == HANDOFF_FIELDS
             and value['schema'] == 'CH5_FIRST_RETURN_VERIFIED_BOOTSTRAP_HANDOFF_V1'
             and all(value[name] is False for name in ('parent_authenticated', 'runtime_admitted', 'scientific_acceptance')),
             'EXACT_UNQUALIFIED_CHANNEL_HANDOFF_REQUIRED')
    _require(all(type(value[name]) is bytes and 0 < len(value[name]) <= (8192 if name in HANDOFF_BYTES[-2:] else 16384)
                 for name in HANDOFF_BYTES) and _digest(value['context_sha256'])
             and _sha(value['parent_context_raw']) == value['context_sha256'], 'CHANNEL_HANDOFF_BYTES_CHANGED')
    reserved = dict(fixed_attempt=8192, capsule_attempt=8192)
    _require(_canonical(value['bootstrap_read_reserved']) == _canonical(reserved)
             and type(value['bootstrap_read_returned']) is dict and set(value['bootstrap_read_returned']) == set(reserved)
             and all(type(value['bootstrap_read_returned'][k]) is int
                     and value['bootstrap_read_returned'][k] == len(value[k + '_raw']) for k in reserved),
             'CHANNEL_HANDOFF_PREPAID_OBSERVATIONS_CHANGED')


def encode_bootstrap_handoff(handoff):
    """Preserve original bytes and early-read observations, never issue a claim."""
    _check_handoff(handoff)
    raw = _canonical(dict(schema='CH5_OUTPUT_CHANNEL_HANDOFF_BYTES_V1',
        components={name: _data(handoff[name]) for name in HANDOFF_BYTES},
        metadata={name: value for name, value in handoff.items() if name not in HANDOFF_BYTES}))
    _require(len(raw) <= 131072, 'CHANNEL_HANDOFF_ENCODING_CAP_EXCEEDED')
    return raw


def decode_bootstrap_handoff(raw, *, expected_context_sha256):
    _require(type(raw) is bytes and 0 < len(raw) <= 131072 and _digest(expected_context_sha256),
             'BOUNDED_EXTERNALLY_PINNED_CHANNEL_HANDOFF_REQUIRED')
    value = _json(raw)
    _require(type(value) is dict and set(value) == {'schema', 'components', 'metadata'}
             and value['schema'] == 'CH5_OUTPUT_CHANNEL_HANDOFF_BYTES_V1' and type(value['components']) is dict
             and set(value['components']) == set(HANDOFF_BYTES) and type(value['metadata']) is dict
             and set(value['metadata']) == HANDOFF_FIELDS - set(HANDOFF_BYTES), 'EXACT_CHANNEL_HANDOFF_ENCODING_REQUIRED')
    result = dict(value['metadata'], **{name: _decode(row, 16384) for name, row in value['components'].items()})
    _check_handoff(result)
    _require(result['context_sha256'] == expected_context_sha256, 'CHANNEL_HANDOFF_EXTERNAL_CONTEXT_CHANGED')
    return result


def _frame(endpoint, direction, sequence, body):
    value = dict(schema='CH5_FIXED_OUTPUT_CHANNEL_FRAME_V1', session_id=endpoint._session_id,
                 record_sha256=_sha(endpoint.record_raw), direction=direction, sequence=sequence, body=body)
    tag = hmac.new(endpoint._secret, _canonical(value), hashlib.sha256).hexdigest()
    raw = _canonical(dict(value, mac=tag))
    _require(len(raw) <= endpoint._frame_cap, 'CHANNEL_FRAME_CAP_EXCEEDED')
    return raw


def _unframe(endpoint, raw, direction, sequence):
    _require(type(raw) is bytes and 0 < len(raw) <= endpoint._frame_cap, 'CHANNEL_FRAME_CAP_EXCEEDED')
    value = _json(raw)
    _require(type(value) is dict and set(value) == {'schema', 'session_id', 'record_sha256', 'direction', 'sequence', 'body', 'mac'}
             and value['schema'] == 'CH5_FIXED_OUTPUT_CHANNEL_FRAME_V1' and _digest(value['mac']), 'EXACT_CHANNEL_FRAME_REQUIRED')
    body = {k: v for k, v in value.items() if k != 'mac'}
    tag = hmac.new(endpoint._secret, _canonical(body), hashlib.sha256).hexdigest()
    _require(hmac.compare_digest(value['mac'], tag), 'CHANNEL_MAC_CHANGED')
    _require(value['record_sha256'] == _sha(endpoint.record_raw)
             and value['session_id'] == endpoint._session_id, 'CHANNEL_RECORD_CHANGED')
    _require(value['direction'] == direction and type(value['sequence']) is int
             and value['sequence'] == sequence, 'CHANNEL_SEQUENCE_CHANGED')
    return value['body']


class _Endpoint:
    def __init__(self, *args, **kwargs):
        raise ValueError('OUTPUT_CHANNEL_FACTORY_REQUIRED')

    def __repr__(self):
        return type(self).__name__ + '(status=' + self._state['status'] + ')'

    def _check(self):
        _require(self._state['status'] == 'OPEN', 'OUTPUT_CHANNEL_TERMINAL')
        _require((self.record_raw, self._session_id, self._frame_cap, self._message_cap) == self._binding
                 and type(self._secret) is bytes and hmac.compare_digest(_sha(self._secret), self._secret_pin),
                 'OUTPUT_CHANNEL_BINDING_CHANGED')

    def _stop(self, error):
        if self._state['status'] == 'OPEN':
            self._state.update(status='STOPPED', failure=type(error).__name__ + ':' + str(error))

    def snapshot(self):
        return dict(schema='CH5_OUTPUT_CHANNEL_OFFLINE_PROTOCOL_V1', status=self._state['status'],
                    failure=self._state['failure'], sequence=self._state['sequence'],
                    record_sha256=_sha(self.record_raw), messages_cap=self._message_cap,
                    request_wire_bytes=self._state['request_wire_bytes'], response_wire_bytes=self._state['response_wire_bytes'],
                    handoff_attempted=self._state['handoff_attempted'], wire_bytes_are_not_output_artifact_bytes=True,
                    parent_authenticated=False, OS_transport_verified=False, native_write_confinement=False,
                    runtime_admitted=False, scientific_acceptance=False, Results=False, REAL_GE=False, new_run_budget=0)


def _endpoint(cls, *, record_raw, expected_record_sha256, key, session_id, max_frame_bytes, max_messages):
    _require(type(record_raw) is bytes and 0 < len(record_raw) <= 32768 and _digest(expected_record_sha256)
             and _sha(record_raw) == expected_record_sha256 and type(_json(record_raw)) is dict,
             'CHANNEL_EXTERNAL_RECORD_PIN_REQUIRED')
    _require(type(key) is bytes and len(key) == 32 and _digest(session_id), 'EXPLICIT_CHANNEL_KEY_AND_SESSION_REQUIRED')
    _require(type(max_frame_bytes) is int and 512 <= max_frame_bytes <= 1048576
             and type(max_messages) is int and 0 < max_messages <= 8192, 'EXPLICIT_FINITE_CHANNEL_LIMITS_REQUIRED')
    result = object.__new__(cls)
    result.record_raw = record_raw
    result._session_id = session_id
    result._secret = key
    result._secret_pin = _sha(key)
    result._frame_cap = max_frame_bytes
    result._message_cap = max_messages
    result._binding = record_raw, session_id, max_frame_bytes, max_messages
    result._state = dict(status='OPEN', failure=None, sequence=0, request_wire_bytes=0,
                         response_wire_bytes=0, handoff_attempted=False, busy=False)
    return result


class OutputChannelServer(_Endpoint):
    def exchange(self, raw):
        state = self._state
        try:
            self._check()
            _require(not state['busy'] and state['sequence'] < self._message_cap, 'CHANNEL_BUSY_OR_MESSAGE_CAP_EXCEEDED')
            state['busy'] = True
            sequence = state['sequence'] + 1
            request = _unframe(self, raw, 'request', sequence)
            state['sequence'] = sequence  # Consumed BEFORE any delegated operation.
            state['request_wire_bytes'] += len(raw)
            _require(type(request) is dict and set(request) == {'operation', 'role', 'append', 'limit', 'payload'},
                     'EXACT_OUTPUT_CHANNEL_REQUEST_REQUIRED')
            _require(all(_same_method(getattr(self._budget, name), key) for name, key in self._budget_keys.items()),
                     'BROKER_BUDGET_METHOD_CHANGED')
            allocation = self._budget.check()
            _require(self._budget.allocation_raw == self._allocation_raw, 'BROKER_ALLOCATION_CHANGED')
            operation, role = request['operation'], request['role']
            _require(type(operation) is str and operation in ('write', 'read', 'handoff'), 'FIXED_BROKER_OPERATION_REQUIRED')
            if operation == 'handoff':
                _require(role is None and request['append'] is None and request['limit'] is None
                         and request['payload'] is None and not state['handoff_attempted'], 'CHANNEL_HANDOFF_ALREADY_ATTEMPTED')
                state['handoff_attempted'] = True
                _require(self._handoff_raw is not None, 'CHANNEL_HANDOFF_NOT_PREPARED')
                returned = self._handoff_raw
            else:
                _require(type(role) is str and role in allocation['roles'], 'FIXED_BROKER_ROLE_REQUIRED')
                if operation == 'write':
                    _require(allocation['roles'][role]['owner'] == 'worker'
                             and role in ('origin', 'worker_log'), 'BROKER_WORKER_WRITE_ROLE_REQUIRED')
                    _require(type(request['append']) is bool and request['limit'] is None
                             and (not request['append'] or role == 'worker_log'), 'EXACT_BROKER_WRITE_MODE_REQUIRED')
                    payload = _decode(request['payload'], 524288)
                    _require(payload, 'NONEMPTY_BROKER_WRITE_REQUIRED')
                    digest = self._budget.write(role, payload, append=request['append'])
                    _require(digest == _sha(payload), 'BROKER_WRITE_RETURN_CHANGED')
                    returned = _canonical(dict(sha256=digest, size=len(payload)))
                else:
                    _require(role in ('fixed_attempt', 'capsule_attempt', 'origin') and request['append'] is None
                             and request['payload'] is None and (request['limit'] is None
                             or type(request['limit']) is int and 0 <= request['limit'] <= 524288), 'EXACT_BROKER_READ_REQUIRED')
                    returned = self._budget.read(role, limit=request['limit'])
                    _require(type(returned) is bytes and len(returned) <= 524288, 'BROKER_READ_RETURN_CAP_EXCEEDED')
            _require(state['status'] == 'OPEN', 'OUTPUT_CHANNEL_TERMINAL')
            response = _frame(self, 'response', sequence, dict(request_sha256=_sha(raw), result=_data(returned)))
            state['response_wire_bytes'] += len(response)
            return response
        except BaseException as error:
            self._stop(error)
            raise
        finally:
            state['busy'] = False


def prepare_output_channel_server(budget, *, handoff_raw, **options):
    result = _endpoint(OutputChannelServer, **options)
    _require(budget.actor == 'worker' and budget._state.get('output_channel') is None
             and budget._state.get('output_channel_server') is None, 'UNUSED_BROKER_STORAGE_BUDGET_REQUIRED')
    allocation = budget.check()
    record = _json(result.record_raw)
    _require(record.get('output_allocation_sha256') == _sha(budget.allocation_raw)
             and record.get('scope_sha256') == allocation['scope_sha256']
             and record.get('counter_identity', {}).get('execution_sha256') == allocation['execution_sha256'],
             'BROKER_SAME_RECORD_ALLOCATION_REQUIRED')
    _require(handoff_raw is None or type(handoff_raw) is bytes and 0 < len(handoff_raw) <= 131072,
             'EXPLICIT_BOUNDED_BROKER_HANDOFF_REQUIRED')
    result._budget = budget
    result._allocation_raw = budget.allocation_raw
    result._budget_keys = {name: _key(getattr(budget, name)) for name in ('check', 'write', 'read')}
    result._handoff_raw = handoff_raw
    budget._state['output_channel_server'] = result
    return result


class OutputChannelClient(_Endpoint):
    def _request(self, operation, role=None, *, append=None, limit=None, raw=None):
        state = self._state
        try:
            self._check()
            _require(not state['busy'] and state['sequence'] < self._message_cap, 'CHANNEL_BUSY_OR_MESSAGE_CAP_EXCEEDED')
            _require(_same_method(self._exchange, self._exchange_key), 'OUTPUT_CHANNEL_TRANSPORT_CHANGED')
            state['busy'] = True
            if operation == 'handoff':
                _require(not state['handoff_attempted'], 'CHANNEL_HANDOFF_ALREADY_ATTEMPTED')
                state['handoff_attempted'] = True
            state['sequence'] += 1
            sequence = state['sequence']
            request = _frame(self, 'request', sequence, dict(operation=operation, role=role, append=append,
                limit=limit, payload=None if raw is None else _data(raw)))
            state['request_wire_bytes'] += len(request)
            response_raw = self._exchange(request)  # Exactly once. Never resend after unknown delivery.
            _require(_same_method(self._exchange, self._exchange_key) and state['status'] == 'OPEN', 'OUTPUT_CHANNEL_TRANSPORT_CHANGED')
            response = _unframe(self, response_raw, 'response', sequence)
            _require(type(response) is dict and set(response) == {'request_sha256', 'result'}
                     and response['request_sha256'] == _sha(request), 'CHANNEL_RESPONSE_REQUEST_CHANGED')
            returned = _decode(response['result'], 524288)
            state['response_wire_bytes'] += len(response_raw)
            return returned
        except BaseException as error:
            self._stop(error)
            raise
        finally:
            state['busy'] = False

    def write(self, role, raw, *, append=False):
        try:
            _require(type(raw) is bytes and 0 < len(raw) <= 524288 and type(append) is bool, 'EXACT_BROKER_WRITE_BYTES_REQUIRED')
            result = _json(self._request('write', role, append=append, raw=raw))
            _require(type(result) is dict and set(result) == {'sha256', 'size'} and result['sha256'] == _sha(raw)
                     and type(result['size']) is int and result['size'] == len(raw), 'BROKER_WRITE_ACK_CHANGED')
            return result['sha256']
        except BaseException as error:
            self._stop(error)
            raise

    def read(self, role, *, limit=None):
        try:
            _require(limit is None or type(limit) is int and 0 <= limit <= 524288, 'EXACT_BROKER_READ_LIMIT_REQUIRED')
            raw = self._request('read', role, limit=limit)
            _require(limit is None or len(raw) <= limit, 'BROKER_READ_RETURN_CAP_EXCEEDED')
            return raw
        except BaseException as error:
            self._stop(error)
            raise

    def handoff(self):
        return self._request('handoff')


def prepare_output_channel_client(*, exchange, **options):
    result = _endpoint(OutputChannelClient, **options)
    _require(callable(exchange), 'EXPLICIT_BROKER_EXCHANGE_REQUIRED')
    result._exchange = exchange
    result._exchange_key = _key(exchange)
    return result
