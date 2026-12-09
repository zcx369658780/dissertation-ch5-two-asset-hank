"""Exchange per-layer offline launch challenges before binding producer returns."""


def main(_argv=None):
    raise ValueError("PROVINCIAL_SCIENTIFIC_WORKER_NOT_ADMITTED")


if __name__ == "__main__":
    main()

import copy
import os
from pathlib import Path

import ch5_provincial_producer_binding as producer

intake = producer.intake
wire = producer.wire
_require = wire._require
SCOPE = "PROVINCIAL_OFFLINE_LAUNCH_HANDSHAKE_PREPARATION"
CHALLENGE_SCHEMA = "CH5_PROVINCIAL_OFFLINE_LAUNCH_CHALLENGE_V1"
ACK_SCHEMA = "CH5_PROVINCIAL_OFFLINE_LAUNCH_ACK_V1"
PROOF_SCHEMA = "CH5_PROVINCIAL_OFFLINE_LAUNCH_PROOF_V1"
PRODUCER_SHA = "458223a16cdbcbf40562b8566c72b3f8d2c0d0600c9e37c516c182f0a48d41e2"
BINDING_FIELD = "_offline_launch_binding"
CONTEXT_FIELDS = ("preparation_sha256", "attempt_sha256", "origin_index", "retry_index", "session_nonce")
FLAGS = dict(producer_authenticated=False, runtime_identity_observed=False, trusted_delivery=False, runtime_admitted=False)


def _sources(schema):
    _require(wire._sha(Path(producer.__file__).read_bytes()) == PRODUCER_SHA,
             "ACCEPTED_PRODUCER_SOURCE_CHANGED")
    return dict(schema=schema, scope=SCOPE, handshake_source_sha256=wire._sha(Path(__file__).read_bytes()),
                producer_source_sha256=PRODUCER_SHA, **FLAGS)


def _identity(value):
    _require(type(value) is dict and set(value) == {"pid", "creation_time_100ns"}
             and all(type(item) is int and item > 0 for item in value.values()),
             "EXACT_POSITIVE_LAUNCH_IDENTITY_REQUIRED")


def _canonical_document(raw, digest):
    wire._bytes(raw)
    _require(wire._sha(raw) == wire._digest(digest), "LAUNCH_DOCUMENT_DIGEST_MISMATCH")
    body = wire._json(raw)
    _require(type(body) is dict and wire._canonical(body) == raw, "CANONICAL_LAUNCH_DOCUMENT_REQUIRED")
    return body


def _challenge(raw, digest, attempt=None):
    body = _canonical_document(raw, digest)
    source = _sources(CHALLENGE_SCHEMA)
    _require(set(body) == set(source) | set(CONTEXT_FIELDS) | {"layer", "process_identity"},
             "EXACT_LAUNCH_CHALLENGE_FIELDS_REQUIRED")
    for key, value in source.items():
        producer.artifacts._equal(body[key], value, "LAUNCH_CHALLENGE_SOURCE_OR_SCOPE_MISMATCH")
    _require(body["layer"] in ("outer", "worker"), "LAUNCH_LAYER_REQUIRED")
    _identity(body["process_identity"])
    for key in ("preparation_sha256", "attempt_sha256", "session_nonce"):
        wire._digest(body[key])
    _require(type(body["origin_index"]) is int and 0 <= body["origin_index"] < 31
             and type(body["retry_index"]) is int and body["retry_index"] >= 0,
             "LAUNCH_ORIGIN_OR_RETRY_INVALID")
    if attempt is not None:
        expected = dict(preparation_sha256=attempt.preparation.preparation_sha256,
                        attempt_sha256=attempt.attempt_sha256, origin_index=attempt.origin.binding.origin_index,
                        retry_index=attempt.accounting.retry_index)
        for key, value in expected.items():
            producer.artifacts._equal(body[key], value, "LAUNCH_CHALLENGE_RESERVATION_MISMATCH")
    return body


def encode_offline_launch_challenge(attempt, *, layer, process_identity, session_nonce):
    _require(type(attempt) is intake.supervision.PreparedSupervisedAttempt
             and attempt.scope == intake.supervision.SCOPE and attempt.runtime_admitted is False,
             "UNADMITTED_SUPERVISED_ATTEMPT_REQUIRED")
    intake._sources(attempt.preparation)
    body = dict(_sources(CHALLENGE_SCHEMA), preparation_sha256=attempt.preparation.preparation_sha256,
                attempt_sha256=attempt.attempt_sha256, origin_index=attempt.origin.binding.origin_index,
                retry_index=attempt.accounting.retry_index, layer=layer, process_identity=process_identity,
                session_nonce=session_nonce)
    raw = wire._canonical(body)
    _challenge(raw, wire._sha(raw), attempt)
    return raw


def acknowledge_offline_launch_challenge(challenge_raw, expected_challenge_sha256, *, self_identity):
    challenge = _challenge(challenge_raw, expected_challenge_sha256)
    _identity(self_identity)
    producer.artifacts._equal(self_identity, challenge["process_identity"], "LAUNCH_SELF_IDENTITY_MISMATCH")
    return wire._canonical(dict(_sources(ACK_SCHEMA), challenge_sha256=expected_challenge_sha256,
        layer=challenge["layer"], session_nonce=challenge["session_nonce"], process_identity=self_identity))


def _exchanges(exchanges, attempt=None):
    _require(type(exchanges) is dict and set(exchanges) == {"outer", "worker"}, "EXACT_LAUNCH_EXCHANGES_REQUIRED")
    decoded = {}
    for layer in ("outer", "worker"):
        exchange = exchanges[layer]
        _require(type(exchange) is dict and set(exchange) == {"challenge_raw", "challenge_sha256", "ack_raw", "ack_sha256"},
                 "EXACT_LAUNCH_EXCHANGE_FIELDS_REQUIRED")
        challenge = _challenge(exchange["challenge_raw"], exchange["challenge_sha256"], attempt)
        _require(challenge["layer"] == layer, "LAUNCH_EXCHANGE_LAYER_MISMATCH")
        ack = _canonical_document(exchange["ack_raw"], exchange["ack_sha256"])
        expected = acknowledge_offline_launch_challenge(exchange["challenge_raw"], exchange["challenge_sha256"],
                                                        self_identity=challenge["process_identity"])
        _require(exchange["ack_raw"] == expected, "LAUNCH_ACK_BINDING_MISMATCH")
        decoded[layer] = dict(challenge=challenge, challenge_sha256=exchange["challenge_sha256"],
                              ack=ack, ack_sha256=exchange["ack_sha256"])
    for key in CONTEXT_FIELDS:
        producer.artifacts._equal(decoded["outer"]["challenge"][key], decoded["worker"]["challenge"][key],
                                 "LAUNCH_EXCHANGE_CONTEXT_MISMATCH")
    producer._processes({layer: decoded[layer]["challenge"]["process_identity"] for layer in decoded})
    return decoded


def _ticket_fields(decoded):
    context = decoded["outer"]["challenge"]
    nonce = wire._sha(wire._canonical({layer: decoded[layer]["challenge_sha256"] for layer in ("outer", "worker")}))
    return dict(producer._sources(), **{key: context[key] for key in CONTEXT_FIELDS if key != "session_nonce"},
                nonce=nonce, processes={layer: decoded[layer]["challenge"]["process_identity"] for layer in decoded})


def encode_offline_launch_proof(attempt, *, exchanges):
    _require(type(attempt) is intake.supervision.PreparedSupervisedAttempt
             and attempt.scope == intake.supervision.SCOPE and attempt.runtime_admitted is False,
             "UNADMITTED_SUPERVISED_ATTEMPT_REQUIRED")
    decoded = _exchanges(exchanges, attempt)
    fields = _ticket_fields(decoded)
    ticket_raw = producer.encode_offline_producer_ticket(attempt, outer_identity=fields["processes"]["outer"],
        worker_identity=fields["processes"]["worker"], nonce=fields["nonce"])
    return wire._canonical(dict(_sources(PROOF_SCHEMA), exchanges=decoded,
                                ticket=wire._json(ticket_raw), ticket_sha256=wire._sha(ticket_raw)))


def _proof(raw, digest, attempt=None):
    body = _canonical_document(raw, digest)
    source = _sources(PROOF_SCHEMA)
    _require(set(body) == set(source) | {"exchanges", "ticket", "ticket_sha256"}, "EXACT_LAUNCH_PROOF_FIELDS_REQUIRED")
    for key, value in source.items():
        producer.artifacts._equal(body[key], value, "LAUNCH_PROOF_SOURCE_OR_SCOPE_MISMATCH")
    exchanges = body["exchanges"]
    _require(type(exchanges) is dict and set(exchanges) == {"outer", "worker"}, "EXACT_LAUNCH_EXCHANGES_REQUIRED")
    encoded = {}
    for layer, exchange in exchanges.items():
        _require(type(exchange) is dict and set(exchange) == {"challenge", "challenge_sha256", "ack", "ack_sha256"},
                 "EXACT_LAUNCH_PROOF_EXCHANGE_REQUIRED")
        encoded[layer] = dict(challenge_raw=wire._canonical(exchange["challenge"]), challenge_sha256=exchange["challenge_sha256"],
                             ack_raw=wire._canonical(exchange["ack"]), ack_sha256=exchange["ack_sha256"])
    decoded = _exchanges(encoded, attempt)
    ticket_raw = wire._canonical(body["ticket"])
    producer._ticket(ticket_raw, body["ticket_sha256"], attempt)
    producer.artifacts._equal(body["ticket"], _ticket_fields(decoded), "LAUNCH_PROOF_TICKET_MISMATCH")
    return body, ticket_raw


def _binding(body, digest, layer):
    exchange = body["exchanges"][layer]
    return dict(schema=PROOF_SCHEMA, scope=SCOPE, proof_sha256=digest, layer=layer,
                challenge_sha256=exchange["challenge_sha256"], ack_sha256=exchange["ack_sha256"])


def bind_offline_launch_record(proof_raw, expected_proof_sha256, *, layer, record):
    body, ticket_raw = _proof(proof_raw, expected_proof_sha256)
    _require(layer in ("outer", "worker"), "LAUNCH_LAYER_REQUIRED")
    _require(type(record) is dict and BINDING_FIELD not in record, "PLAIN_UNBOUND_LAUNCH_RECORD_REQUIRED")
    result = copy.deepcopy(record)
    result[BINDING_FIELD] = _binding(body, expected_proof_sha256, layer)
    return producer.bind_offline_producer_record(ticket_raw, body["ticket_sha256"], layer=layer, record=result)


def _retain(directory, digest, raw):
    parent = Path(directory) / "launch_handshakes"
    parent.mkdir(exist_ok=True)
    intake.accounting._directory(parent)
    target = parent / digest
    target.mkdir(exist_ok=True)
    intake.accounting._directory(target)
    path = target / "LAUNCH_PROOF.json"
    if os.path.lexists(path):
        _require(intake.accounting._read(path) == raw, "LAUNCH_PROOF_ARCHIVE_CONFLICT")
    else:
        intake.accounting._atomic_write(path, raw)


def settle_offline_launch_returns(directory, preparation, attempt_sha256, *, proof_raw, expected_proof_sha256,
                                  outer_raw, expected_outer_sha256, worker_raw, expected_worker_sha256,
                                  artifact_files, retryable=False):
    _require(type(retryable) is bool, "EXPLICIT_OFFLINE_RETRY_BOOLEAN_REQUIRED")
    document = intake.scheduler.read_offline_schedule(directory, preparation)
    row = next((item for item in document["rows"] if item["attempt_sha256"] == attempt_sha256), None)
    _require(row is not None, "OFFLINE_RESERVATION_NOT_FOUND")
    attempt = intake.supervision.prepare_supervised_attempt(preparation, row["origin_index"],
        intake.supervision.AttemptAccounting(row["attempt_index"], row["accounted_before_ns"], row["retry_index"]),
        now_ns=row["created_ns"], settlement_margin_ns=row["settlement_margin_ns"])
    _require(attempt.attempt_sha256 == attempt_sha256, "OFFLINE_ATTEMPT_DIGEST_MISMATCH")
    body, ticket_raw = _proof(proof_raw, expected_proof_sha256, attempt)
    identity, _classifier = intake._sources(preparation)
    for layer, raw, digest in (("outer", outer_raw, expected_outer_sha256), ("worker", worker_raw, expected_worker_sha256)):
        envelope = intake._decode(raw, digest, identity, attempt, layer)
        record = envelope["worker_record"]
        _require(type(record) is dict and BINDING_FIELD in record, "LAUNCH_RECORD_BINDING_REQUIRED")
        producer.artifacts._equal(record[BINDING_FIELD], _binding(body, expected_proof_sha256, layer),
                                 "LAUNCH_RECORD_BINDING_MISMATCH")
    _retain(directory, expected_proof_sha256, proof_raw)
    result = producer.settle_offline_producer_returns(directory, preparation, attempt_sha256,
        ticket_raw=ticket_raw, expected_ticket_sha256=body["ticket_sha256"],
        outer_raw=outer_raw, expected_outer_sha256=expected_outer_sha256,
        worker_raw=worker_raw, expected_worker_sha256=expected_worker_sha256,
        artifact_files=artifact_files, retryable=retryable)
    return dict(result, launch_proof_sha256=expected_proof_sha256, launch_challenge_acknowledged=True,
                producer_authenticated=False, runtime_identity_observed=False, trusted_delivery=False)


def execute_launch_handshake_provincial_attempt(_attempt, **_arguments):
    raise ValueError("PROVINCIAL_SCIENTIFIC_WORKER_NOT_ADMITTED")
