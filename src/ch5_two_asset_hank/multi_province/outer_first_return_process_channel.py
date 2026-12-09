"""One same-record parent/child conversation over exclusively inherited pipes.

Peer ownership and Job checks are performed by the supervising adapter, not by
JSON or a shared secret in argv/files. No socket, listener or run grant exists
here. Explicit injected streams/verifiers permit offline checks only.
"""
import base64
import hashlib
import json
import re

BINDINGS = {'startup_packet_sha256','contract_sha256','context_sha256','decision_sha256','scope_sha256',
            'original_packet_sha256','counter_identity','capsule_sha256','worker_declaration_sha256',
            'output_allocation_sha256','fixed_attempt_sha256','capsule_attempt_sha256'}


def _need(ok, reason):
    if not ok:
        raise ValueError(reason)


def _sha(raw): return hashlib.sha256(raw).hexdigest()


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def _json(raw):
    def pairs(items):
        result = {}
        for k,v in items:
            _need(k not in result,'DUPLICATE_PROCESS_CHANNEL_KEY');result[k]=v
        return result
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda _:(_ for _ in ()).throw(ValueError('NONFINITE_CHANNEL_JSON')))


def _digest(value):
    return type(value) is str and re.fullmatch('[0-9a-f]{64}',value) is not None


def _encode(raw): return base64.b64encode(raw).decode('ascii')


def _decode(text, cap):
    _need(type(text) is str and len(text)<=4*((cap+2)//3),'BOUNDED_PROCESS_CHANNEL_BYTES_REQUIRED')
    raw=base64.b64decode(text,validate=True)
    _need(0<len(raw)<=cap,'BOUNDED_PROCESS_CHANNEL_BYTES_REQUIRED');return raw


class ParentWorkerChannel:
    def __init__(self, boot, *, nonce, parent_pid, deadline_ns, max_messages, verify_peer, verify_boundary, finish, fail):
        _need(type(boot) is dict and set(boot)=={'schema','bindings','entry','environment_sha256','file_manifest_sha256'}
              and boot['schema']=='CH5_PARENT_WORKER_BOOT_V1' and type(boot['bindings']) is dict
              and set(boot['bindings'])==BINDINGS and _digest(boot['environment_sha256'])
              and _digest(boot['file_manifest_sha256']) and _digest(nonce), 'EXACT_PROCESS_BOOT_REQUIRED')
        _need(all(_digest(v) for k,v in boot['bindings'].items() if k!='counter_identity')
              and type(boot['bindings']['counter_identity']) is dict,'EXACT_PROCESS_BINDINGS_REQUIRED')
        _need(type(parent_pid) is int and parent_pid>0 and type(deadline_ns) is int and deadline_ns>0
              and type(max_messages) is int and 0<max_messages<=8192
              and all(callable(m) for m in (verify_peer,verify_boundary,finish,fail)), 'EXPLICIT_PROCESS_CHANNEL_PORTS_REQUIRED')
        self.boot_raw=_canonical(boot);self.nonce=nonce;self.parent_pid=parent_pid
        self.deadline_ns=deadline_ns;self.max_messages=max_messages
        self._peer,self._boundary,self._finish,self._fail=verify_peer,verify_boundary,finish,fail
        self.status,self.failure,self.audit_failure='PREPARED',None,None
        self.record_raw=None;self.requests=0;self.result=None
        self._checked=set()
        self._evidence={}

    def _record(self, raw, pid, bindings, manifest_pin):
        record=_json(raw)
        _need(type(record) is dict and all(_canonical(record.get(k))==_canonical(v) for k,v in bindings.items())
              and record.get('observed_pid')==pid and type(record.get('observed_pid')) is int
              and record.get('observed_parent_pid')==self.parent_pid
              and type(record.get('observed_parent_pid')) is int
              and record.get('deny_unrouted_and_native_writes') is False
              and record.get('deny_unapproved_descendants') is True
              and record.get('file_protection')==dict(mode='OWNER_ADOPTED_LIGHT_FIRST_LOCAL_TRIAL',
                  manifest_sha256=manifest_pin), 'FOREIGN_PROCESS_STARTUP_RECORD')
        if self.record_raw is None:self.record_raw=raw
        _need(self.record_raw==raw,'PROCESS_STARTUP_RECORD_CHANGED')

    def serve(self, pipe, resources):
        _need(self.status=='PREPARED','UNUSED_PARENT_WORKER_CHANNEL_REQUIRED')
        self.status='ACTIVE'
        try:
            hello=_json(pipe.receive())
            _need(type(hello) is dict and set(hello)=={'schema','pid','creation_time_100ns'}
                  and hello['schema']=='CH5_PRIVATE_CHILD_HELLO_V1'
                  and type(hello['pid']) is int and hello['pid']==resources.process_id
                  and type(hello['creation_time_100ns']) is int
                  and hello['creation_time_100ns']==resources.creation_time_100ns,'OWNED_CHILD_HELLO_REQUIRED')
            _need(self._peer(hello) is None,'PEER_VERIFIER_MUST_CHECK_OR_RAISE')
            boot=_json(self.boot_raw)
            envelope=dict(boot=boot,nonce=self.nonce,parent_pid=self.parent_pid,child=hello,deadline_ns=self.deadline_ns)
            pipe.send(_canonical(envelope))
            for sequence in range(1,self.max_messages+1):
                raw=pipe.receive();value=_json(raw);self.requests=sequence
                _need(type(value) is dict and set(value)=={'schema','nonce','sequence','operation','body'}
                      and value['schema']=='CH5_PRIVATE_PROCESS_REQUEST_V1' and value['nonce']==self.nonce
                      and type(value['sequence']) is int and value['sequence']==sequence
                      and type(value['body']) is dict,'PROCESS_CHANNEL_SEQUENCE_OR_NONCE_CHANGED')
                _need(self._peer(hello) is None,'PEER_VERIFIER_MUST_CHECK_OR_RAISE')
                op,body=value['operation'],value['body']
                reply=None
                if op=='CHECK':
                    _need(set(body)=={'kind','record_b64','record_sha256','evidence_b64','evidence_sha256'}
                          and body['kind'] in ('parent','process','environment')
                          and _digest(body['record_sha256']) and _digest(body['evidence_sha256']),
                          'EXACT_PROCESS_BOUNDARY_REQUEST_REQUIRED')
                    record=self.record_raw if body['record_b64'] is None else _decode(body['record_b64'],16384)
                    _need(type(record) is bytes and _sha(record)==body['record_sha256'],'PROCESS_CACHED_RECORD_CHANGED')
                    evidence=self._evidence.get(body['kind']) if body['evidence_b64'] is None else _decode(body['evidence_b64'],65536)
                    _need(type(evidence) is bytes and _sha(evidence)==body['evidence_sha256'],'PROCESS_CACHED_EVIDENCE_CHANGED')
                    self._record(record,hello['pid'],boot['bindings'],boot['file_manifest_sha256'])
                    if body['kind']=='environment':
                        _need(_sha(evidence)==boot['environment_sha256'],'CHILD_ENVIRONMENT_CHANGED')
                    _need(self._boundary(body['kind'],record,evidence) is None,'BOUNDARY_VERIFIER_MUST_CHECK_OR_RAISE')
                    self._checked.add(body['kind'])
                    self._evidence[body['kind']]=evidence
                elif op=='FINISH':
                    _need(self._checked=={'parent','process','environment'} and self.record_raw is not None
                          and set(body)=={'result_b64'},'PROCESS_RESULT_BEFORE_BOUNDARIES')
                    result=_decode(body['result_b64'],1024*1024)
                    reply=self._finish(result,self.record_raw)
                    _need(type(reply) is dict and reply.get('runtime_admitted') is False
                          and reply.get('scientific_acceptance') is False,'UNQUALIFIED_PROCESS_FINISH_RECEIPT_REQUIRED')
                    self.result=reply
                elif op=='FAIL':
                    _need(set(body)=={'failure'} and type(body['failure']) is str and len(body['failure'])<=4096,
                          'BOUNDED_CHILD_FAILURE_REQUIRED')
                    raise RuntimeError('CHILD_FAILURE:'+body['failure'])
                else:
                    raise ValueError('UNEXPECTED_PROCESS_CHANNEL_OPERATION')
                pipe.send(_canonical(dict(schema='CH5_PRIVATE_PROCESS_REPLY_V1',nonce=self.nonce,sequence=sequence,
                    request_sha256=_sha(raw),body=reply)))
                if op=='FINISH':
                    self.status='RETURNED_UNACCEPTED';return self.result
            raise ValueError('PROCESS_CHANNEL_MESSAGE_CAP_EXCEEDED')
        except BaseException as error:
            self.status,self.failure='STOPPED',type(error).__name__+':'+str(error)
            try:self._fail(error)
            except BaseException as audit:self.audit_failure=type(audit).__name__+':'+str(audit)
            raise

    def snapshot(self):
        return dict(status=self.status,failure=self.failure,audit_failure=self.audit_failure,requests=self.requests,
                    boot_sha256=_sha(self.boot_raw),record_sha256=None if self.record_raw is None else _sha(self.record_raw),
                    cross_process_qualified=False,runtime_admitted=False,scientific_acceptance=False,NEW_RUN_BUDGET=0)


class ChildParentChannel:
    def __init__(self, pipe, *, pid, creation_time_100ns, parent_pid, environment):
        _need(type(pid) is int and pid>0 and type(creation_time_100ns) is int and creation_time_100ns>0
              and type(parent_pid) is int and parent_pid>0 and callable(environment),'EXPLICIT_CHILD_PROCESS_OBSERVATION_REQUIRED')
        self.pipe,self.environment=pipe,environment
        self.status,self.failure,self.sequence='CONNECTING',None,0
        self._record_raw=None;self._evidence={}
        self.hello=dict(schema='CH5_PRIVATE_CHILD_HELLO_V1',pid=pid,creation_time_100ns=creation_time_100ns)
        try:
            pipe.send(_canonical(self.hello));boot=_json(pipe.receive())
            _need(type(boot) is dict and set(boot)=={'boot','nonce','parent_pid','child','deadline_ns'}
                  and _digest(boot['nonce']) and type(boot['parent_pid']) is int and boot['parent_pid']==parent_pid
                  and boot['child']==self.hello and type(boot['deadline_ns']) is int and boot['deadline_ns']>0,
                  'PRIVATE_PARENT_BOOT_PEER_CHANGED')
            self.boot,self.nonce=boot['boot'],boot['nonce'];self.deadline_ns=boot['deadline_ns'];self.status='ACTIVE'
        except BaseException as error:
            self.status,self.failure='STOPPED',type(error).__name__+':'+str(error);raise

    def _request(self, operation, body):
        _need(self.status=='ACTIVE','ACTIVE_CHILD_PARENT_CHANNEL_REQUIRED')
        try:
            self.sequence+=1
            raw=_canonical(dict(schema='CH5_PRIVATE_PROCESS_REQUEST_V1',nonce=self.nonce,sequence=self.sequence,
                                operation=operation,body=body))
            self.pipe.send(raw);reply=_json(self.pipe.receive())
            _need(type(reply) is dict and set(reply)=={'schema','nonce','sequence','request_sha256','body'}
                  and reply['schema']=='CH5_PRIVATE_PROCESS_REPLY_V1' and reply['nonce']==self.nonce
                  and type(reply['sequence']) is int and reply['sequence']==self.sequence
                  and reply['request_sha256']==_sha(raw),'PRIVATE_PARENT_REPLY_CHANGED')
            return reply['body']
        except BaseException as error:
            self.status,self.failure='STOPPED',type(error).__name__+':'+str(error);raise

    def _check(self, kind, record):
        try:
            evidence=self.environment() if kind=='environment' else b'{}'
            _need(type(evidence) is bytes and type(record) is bytes,'EXACT_CHILD_ENVIRONMENT_BYTES_REQUIRED')
            _need(self._record_raw is None or self._record_raw==record,'PROCESS_STARTUP_RECORD_CHANGED')
            _need(kind not in self._evidence or self._evidence[kind]==evidence,'PROCESS_ENVIRONMENT_CHANGED_AFTER_BIND')
            body=dict(kind=kind,record_sha256=_sha(record),evidence_sha256=_sha(evidence),
                      record_b64=_encode(record) if self._record_raw is None else None,
                      evidence_b64=_encode(evidence) if kind not in self._evidence else None)
            _need(self._request('CHECK',body) is None,'PROCESS_BOUNDARY_REPLY_CHANGED')
            self._record_raw=record;self._evidence[kind]=evidence
        except BaseException as error:
            self.fail(error);raise

    def check_parent(self, raw):self._check('parent',raw)
    def check_process(self, raw):self._check('process',raw)
    def check_environment(self, raw):self._check('environment',raw)

    def finish(self, raw):
        try:
            reply=self._request('FINISH',dict(result_b64=_encode(raw)))
            _need(type(reply) is dict and reply.get('runtime_admitted') is False
                  and reply.get('scientific_acceptance') is False,'UNQUALIFIED_PROCESS_FINISH_RECEIPT_REQUIRED')
            self.status='RETURNED_UNACCEPTED';return reply
        except BaseException as error:
            self.status,self.failure='STOPPED',type(error).__name__+':'+str(error);raise

    def fail(self, error):
        # A one-way best effort failure, never wait for or retry a failed channel.
        try:
            if self.status=='ACTIVE':
                self.sequence+=1
                self.pipe.send(_canonical(dict(schema='CH5_PRIVATE_PROCESS_REQUEST_V1',nonce=self.nonce,sequence=self.sequence,
                    operation='FAIL',body=dict(failure=(type(error).__name__+':'+str(error))[:4096]))))
        except BaseException:
            pass
        finally:
            self.status,self.failure='STOPPED',type(error).__name__+':'+str(error)


def validate_child_result(raw, record_raw, *, contract_raw, target, np, parent_output_budget,
                          origin_loader, final_file_audit):
    """Collect the original same-target C/g artifact through the parent quota.

    This checks the declared six-phase receipt and bound artifact. It never
    converts first-return evidence into strict scientific acceptance.
    """
    value=_json(raw);record=_json(record_raw);contract=_json(contract_raw)
    _need(type(value) is dict and set(value)=={'schema','artifact_sha256','counter_receipt_b64','file_audit',
              'startup_snapshot','runtime_admitted','scientific_acceptance','Results','REAL_GE'}
          and value['schema']=='CH5_FIRST_RETURN_CHILD_RESULT_V1' and _digest(value['artifact_sha256'])
          and all(value[k] is False for k in ('runtime_admitted','scientific_acceptance','Results','REAL_GE')),
          'EXACT_UNQUALIFIED_CHILD_RESULT_REQUIRED')
    _need(record['contract_sha256']==_sha(contract_raw),'CHILD_RESULT_CONTRACT_CHANGED')
    counter=_json(_decode(value['counter_receipt_b64'],1024*1024))
    _need(counter['status']=='SEALED' and counter['stop_reason'] is None
          and _canonical(counter['identity'])==_canonical(contract['counter_identity'])
          and _canonical(counter['declared_limits'])==_canonical(contract['limits'])
          and all(counter[k] is False for k in ('runtime_admitted','consumer_ready','scientific_acceptance',
                    'formal_ha_accepted','Results','model_activation','REAL_GE','live_counts_enforced'))
          and type(counter['event_count']) is int and 0<counter['event_count']<=contract['event_limit']
          and type(counter['last_elapsed_ns']) is int and 0<=counter['last_elapsed_ns']<=contract['limits']['wall_clock_seconds']*1_000_000_000
          and type(counter['peak_process_commit_bytes']) is int and 0<=counter['peak_process_commit_bytes']<=contract['limits']['process_commit_bytes']
          and all(type(counter['normal_returns']['phase.'+p]) is int and type(counter['validated_returns']['phase.'+p]) is int
                  and counter['normal_returns']['phase.'+p]==1 and counter['validated_returns']['phase.'+p]==1
                  for p in ('initializer','hjb','kfe','aggregate','at_tax','reply')),
          'CHILD_DECLARED_PHASE_RECEIPT_CHANGED')
    audit=value['file_audit'];snapshot=value['startup_snapshot']
    _need(audit['status']=='AUDITED_NOT_OS_ISOLATED' and audit['manifest_sha256']==record['file_protection']['manifest_sha256']
          and audit['contract_sha256']==record['contract_sha256'] and audit['native_write_isolation'] is False
          and snapshot['status']=='OFFLINE_ROOT_RETURNED_NOT_RUNTIME_ACCEPTED'
          and snapshot['runtime_admitted'] is False,'CHILD_FINAL_FILE_AUDIT_CHANGED')
    _need(callable(final_file_audit) and final_file_audit() is None,'PARENT_FINAL_FILE_AUDIT_MUST_CHECK_OR_RAISE')
    output=origin_loader(target,expected_artifact_sha256=value['artifact_sha256'],np=np,output_budget=parent_output_budget)
    _need(output.artifact_sha256==value['artifact_sha256'],'PARENT_ORIGINAL_OUTPUT_DIGEST_CHANGED')
    return dict(status='ROOT_ARTIFACT_VERIFIED_NOT_SCIENTIFICALLY_ACCEPTED',artifact_sha256=output.artifact_sha256,
        child_counter_receipt_sha256=_sha(_decode(value['counter_receipt_b64'],1024*1024)),
        original_C_g_snapshot_verified=True,runtime_admitted=False,scientific_acceptance=False,Results=False,REAL_GE=False)
