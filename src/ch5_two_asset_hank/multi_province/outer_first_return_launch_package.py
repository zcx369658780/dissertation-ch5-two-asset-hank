"""Prepare a complete finite first-return candidate without granting a run.

Original A inputs/source pins/target and the fixed scope ledger are preserved.
Only a new proposed capsule/declaration/allocation/contract are made. The new
private launcher still needs an externally trusted finite Owner decision.
"""
import base64
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import secrets
import stat


def _need(ok,reason):
    if not ok:raise ValueError(reason)

def _sha(raw):return hashlib.sha256(raw).hexdigest()

def _canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()

def _save(path,raw):
    with path.open('xb') as f:
        _need(f.write(raw)==len(raw),'LAUNCH_PACKAGE_PARTIAL_WRITE_RETAINED');f.flush();os.fsync(f.fileno())
    path.chmod(stat.S_IRUSR)


ARTIFACTS={'contract.json','worker_declaration.json','output_allocation.json','startup_packet.json','file_manifest.json',
    'environment_expected.json','entry.json','review.json','worker/first_return_worker.py','worker/worker_capsule.json',
    'parent_support/launcher.py','parent_support/supervisor.py'}


def _bind_package_metadata(package):
    names=('root','working','contract','module','declaration_raw','capsule_raw','allocation_raw','parent_budget',
           'packet_raw','files','entry_raw','environment_raw','source_preparation','artifact_manifest_raw')
    package._pinned_refs={k:getattr(package,k) for k in names}


def _artifact_read(path,row,startup):
    path=startup._safe(path);before=path.stat()
    _need(stat.S_ISREG(before.st_mode) and type(row['bytes']) is int and 0<row['bytes']==before.st_size<=4*1024*1024,
          'BOUNDED_LAUNCH_ARTIFACT_REQUIRED')
    with path.open('rb') as f:
        opened=os.fstat(f.fileno());_need((opened.st_dev,opened.st_ino)==(before.st_dev,before.st_ino),'LAUNCH_ARTIFACT_OPEN_CHANGED')
        raw=f.read(row['bytes']+1)
    after=startup._safe(path).stat()
    key=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
    _need(key(before)==key(after) and len(raw)==row['bytes'] and _sha(raw)==row['sha256'],'LAUNCH_ARTIFACT_BYTES_CHANGED')
    return raw


class LaunchPackage:
    def __init__(self,*args,**kwargs):raise ValueError('FIRST_RETURN_LAUNCH_PACKAGE_FACTORY_REQUIRED')
    def snapshot(self):
        return dict(status=self.status,contract_sha256=_sha(self.contract.contract_json),
            startup_packet_sha256=_sha(self.packet_raw),capsule_sha256=_sha(self.capsule_raw),
            worker_declaration_sha256=_sha(self.declaration_raw),file_manifest_sha256=_sha(self.files.manifest_raw),
            original_fixed_scope=self.original_scope,actual_owner_run_decision=self.decision_sha256,NEW_RUN_BUDGET=0,
            runtime_admitted=False,scientific_acceptance=False,Results=False,REAL_GE=False,
            actual_OS_backend_qualified=False,cross_process_qualified=False)
    def check(self):
        _need(all(getattr(self,k) is value for k,value in self._pinned_refs.items())
              and self.package_pin==_sha(self.artifact_manifest_raw),'LAUNCH_PACKAGE_METADATA_CHANGED')


def prepare_first_return_launch_package(prepared, *, root, frozen_source_root, original_startup_raw,
        support_sources, parent_support_sources, program, files, startup, pipe, dependency_config):
    """Engineering IO only. No reservation, consumption, kernel or solver call."""
    prepared.check();old=prepared.session.contract;module=prepared._state['session_module']
    attempts,budgets=module.attempts,module.budgets
    d=json.loads(old.contract_json)
    _need(old._state['status']=='PREPARED' and prepared.session.snapshot()['status']=='PREPARED',
          'UNUSED_ORIGINAL_A_PREPARATION_REQUIRED')
    root=Path(root)
    _need(root.is_absolute() and '..' not in root.parts and not root.exists(),'NEW_LAUNCH_CANDIDATE_ROOT_REQUIRED')
    startup._safe(root.parent);root.mkdir()
    working=root/'worker';working.mkdir()
    _need(type(parent_support_sources) is dict and set(parent_support_sources)=={'launcher','supervisor'},
          'EXACT_PARENT_SUPPORT_SOURCES_REQUIRED')
    (root/'parent_support').mkdir()
    for role,path in parent_support_sources.items():
        path=startup._safe(path);raw=path.read_bytes()
        _need(0<len(raw)<=1024*1024,'BOUNDED_PARENT_SUPPORT_SOURCE_REQUIRED')
        _save(root/'parent_support'/(role+'.py'),raw)
    copies_root=root/'copies/inputs'
    _need(type(support_sources) is dict and set(support_sources)=={'program','startup','files','pipe','channel'},
          'EXACT_LAUNCH_SUPPORT_SOURCES_REQUIRED')
    support={};copy_rows=[]
    value,components=startup.inspect_startup_packet(original_startup_raw,expected_sha256=_sha(original_startup_raw))
    source=json.loads(base64.b64decode(json.loads(components['transport'])['source_plan_b64'],validate=True))
    for row in source['files']:
        source_path=startup._safe(Path(frozen_source_root)/row['path'])
        copy_rows.append(dict(source=str(source_path),relative_path=row['path'],bytes=row['byte_count'],sha256=row['sha256']))
    for role,path in support_sources.items():
        path=startup._safe(path);raw=path.read_bytes();name='support/'+role+'.py'
        support[role]=dict(path=str(copies_root/name),bytes=len(raw),sha256=_sha(raw))
        copy_rows.append(dict(source=str(path),relative_path=name,bytes=len(raw),sha256=_sha(raw)))
    capsule_source=program.build_child_capsule_source(support)
    worker_path=working/'first_return_worker.py';_save(worker_path,capsule_source)
    plan=old.plan
    capsule=attempts.capsules.encode_worker_capsule(capsule_source,filename=worker_path.name,argv=[],
        execution_sha256=plan.execution_sha256,source_manifest_sha256=_sha(plan.source_plan),record_sha256=plan.binding.binding_sha256)
    capsule_path=working/'worker_capsule.json';_save(capsule_path,capsule)
    declaration=json.loads(old._state['worker_declaration_raw'])
    declaration.update(worker_path=str(worker_path),worker_sha256=_sha(capsule_source),working_directory=str(working),argv=[],
                       capsule_path=str(capsule_path),capsule_sha256=_sha(capsule),
                       attempt_path=str(working/(plan.binding.binding_sha256+'.attempt.json')))
    declaration_raw=_canonical(declaration)
    identity=replace(old.identity,worker_claim_sha256=_sha(declaration_raw))
    allocation=budgets.prepare_first_return_output_allocation(plan,original_packet_sha256=d['original_packet_sha256'],
        ledger_root=old.ledger_root,worker_root=working,output_target=old.output_target,limits=d['limits'],bootstrap_metered=True)
    contract=attempts.prepare_first_return_attempt_contract(plan,identity,policy_raw=old._state['policy_raw'],
        expected_policy_sha256=d['policy_sha256'],original_packet=prepared.session.worker_entry.inputs.original_packet,
        limits=d['limits'],event_limit=d['event_limit'],cleanup_wait_ms=d['cleanup_wait_ms'],ledger_root=old.ledger_root,
        expected_ledger_anchor_sha256=d['ledger_anchor_sha256'],worker_declaration_raw=declaration_raw,capsule_raw=capsule,
        output_target=old.output_target,output_allocation_raw=allocation,expected_output_allocation_sha256=_sha(allocation))
    fresh=json.loads(contract.contract_json)
    _need(fresh['scope_sha256']==d['scope_sha256'] and fresh['ledger_root']==d['ledger_root']
          and fresh['ledger_anchor_sha256']==d['ledger_anchor_sha256']
          and fresh['output_target_sha256']==d['output_target_sha256'],'ORIGINAL_A_SCOPE_LEDGER_OR_TARGET_CHANGED')
    budget=budgets.prepare_first_return_output_budget(allocation,expected_sha256=_sha(allocation),actor='parent')
    attempts.bind_first_return_output_budget(contract,budget)
    outputs={r:json.loads(allocation)['roles'][r]['path'] for r in ('origin','worker_log')}
    protected=files.prepare_local_trial_files(root/'copies',tuple(copy_rows),contract_sha256=_sha(contract.contract_json),
        worker_output_paths=outputs,max_copy_bytes=4*1024*1024)
    value['source_root']=str(frozen_source_root);source_packet=startup._canonical(value)
    packet=startup.prepare_light_startup_packet(source_packet,expected_sha256=_sha(source_packet),local_files=protected)
    raw_env=program.observe_environment(prepared.bundle.plan.external_modules,
        thread_environment={k:declaration['environment'][k] for k in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS')})
    entry=dict(schema='CH5_LIGHT_WORKER_PROGRAM_ENTRY_V1',startup_packet_b64=base64.b64encode(packet).decode(),
        worker_declaration_b64=base64.b64encode(declaration_raw).decode(),capsule_b64=base64.b64encode(capsule).decode(),
        file_manifest_b64=base64.b64encode(protected.manifest_raw).decode(),
        namespace='_ch5_verified_first_return_A_private_child',dependency_config=dependency_config)
    control_room=pipe.output_channel_headroom(allocation)
    fields=json.loads(contract.contract_json)
    binding={k:fields[k] for k in ('scope_sha256','original_packet_sha256','counter_identity','capsule_sha256',
                                 'worker_declaration_sha256','output_allocation_sha256')}
    binding.update({k:'f'*64 for k in ('startup_packet_sha256','contract_sha256','context_sha256',
        'decision_sha256','fixed_attempt_sha256','capsule_attempt_sha256')})
    envelope=dict(boot=dict(schema='CH5_PARENT_WORKER_BOOT_V1',bindings=binding,entry=entry,
        environment_sha256=_sha(raw_env),file_manifest_sha256=_sha(protected.manifest_raw)),nonce='f'*64,
        parent_pid=0xFFFFFFFF,child=dict(schema='CH5_PRIVATE_CHILD_HELLO_V1',pid=0xFFFFFFFF,creation_time_100ns=(1<<64)-1),
        deadline_ns=(1<<64)-1)
    _need(len(_canonical(envelope))+4+65536<=control_room,'INSUFFICIENT_EXISTING_CONTROL_BYTE_HEADROOM')
    result=object.__new__(LaunchPackage)
    for k,v in dict(status='PREPARED_NO_RUN_DECISION',root=root,working=working,contract=contract,module=module,
        declaration_raw=declaration_raw,capsule_raw=capsule,allocation_raw=allocation,parent_budget=budget,
        packet_raw=packet,files=protected,original_scope=d['scope_sha256'],entry_raw=_canonical(entry),environment_raw=raw_env,
        source_preparation=prepared,decision_sha256=None).items():setattr(result,k,v)
    for name,raw in (('contract.json',contract.contract_json),('worker_declaration.json',declaration_raw),
                     ('output_allocation.json',allocation),('startup_packet.json',packet),
                     ('file_manifest.json',protected.manifest_raw),('environment_expected.json',raw_env),
                     ('entry.json',_canonical(entry)),('review.json',_canonical(result.snapshot()))):_save(root/name,raw)
    manifest=_canonical(dict(schema='CH5_EXACT_LAUNCH_ARTIFACTS_V1',contract_sha256=_sha(contract.contract_json),
        files=[dict(path=p,bytes=(root/p).stat().st_size,sha256=_sha((root/p).read_bytes())) for p in sorted(ARTIFACTS)]))
    _save(root/'artifact_manifest.json',manifest)
    result.artifact_manifest_raw=manifest;result.package_pin=_sha(manifest);_bind_package_metadata(result)
    _need(json.loads(contract.counter.snapshot().receipt_json)['event_count']==0,'PREPARATION_MUST_NOT_CREATE_COUNTER_EVENT')
    return result


def restore_first_return_launch_package(root, *, expected_manifest_sha256, startup, files, external_modules):
    """Reopen the exact reviewed candidate; no replacement artifacts or claims."""
    root=startup._safe(root)
    path=root/'artifact_manifest.json'
    manifest_raw=_artifact_read(path,dict(bytes=path.stat().st_size,sha256=expected_manifest_sha256),startup)
    manifest=startup._json(manifest_raw)
    _need(type(manifest) is dict and set(manifest)=={'schema','contract_sha256','files'}
          and manifest['schema']=='CH5_EXACT_LAUNCH_ARTIFACTS_V1' and type(manifest['files']) is list
          and len(manifest['files'])==len(ARTIFACTS) and {r['path'] for r in manifest['files']}==ARTIFACTS,
          'EXACT_REVIEWED_LAUNCH_ARTIFACTS_REQUIRED')
    raw={r['path']:_artifact_read(root/r['path'],r,startup) for r in manifest['files']}
    _need(_sha(raw['contract.json'])==manifest['contract_sha256'],'REVIEWED_LAUNCH_CONTRACT_CHANGED')
    prepared=startup._prepare_startup_entry(raw['startup_packet.json'],expected_sha256=_sha(raw['startup_packet.json']),
        contract_raw=raw['contract.json'],expected_contract_sha256=manifest['contract_sha256'],
        worker_declaration_raw=raw['worker_declaration.json'],capsule_raw=raw['worker/worker_capsule.json'],
        allocation_raw=raw['output_allocation.json'],external_modules=external_modules,
        namespace='_ch5_verified_restored_parent_A_private')
    module=prepared._state['session_module'];c=prepared.session.contract
    protected=files.restore_local_trial_files(raw['file_manifest.json'],expected_sha256=_sha(raw['file_manifest.json']),
        expected_contract_sha256=manifest['contract_sha256'],max_copy_bytes=4*1024*1024)
    budget=module.budgets.prepare_first_return_output_budget(raw['output_allocation.json'],
        expected_sha256=_sha(raw['output_allocation.json']),actor='parent')
    module.attempts.bind_first_return_output_budget(c,budget)
    result=object.__new__(LaunchPackage)
    for k,v in dict(status='PREPARED_NO_RUN_DECISION',root=root,working=root/'worker',contract=c,module=module,
        declaration_raw=raw['worker_declaration.json'],capsule_raw=raw['worker/worker_capsule.json'],
        allocation_raw=raw['output_allocation.json'],parent_budget=budget,packet_raw=raw['startup_packet.json'],files=protected,
        original_scope=json.loads(c.contract_json)['scope_sha256'],entry_raw=raw['entry.json'],environment_raw=raw['environment_expected.json'],
        source_preparation=prepared,decision_sha256=None,artifact_manifest_raw=manifest_raw,package_pin=expected_manifest_sha256).items():setattr(result,k,v)
    _bind_package_metadata(result);result.check();return result


def execute_first_return_launch_package(package):
    raise ValueError('FIRST_RETURN_LAUNCH_PACKAGE_RUNTIME_NOT_ADMITTED')


def _execute_launch_package(package, *, decision_raw, expected_decision_sha256, native_backend_module,
                            supervisor, pipe_module, channel_module, final_original_audit):
    """Private finite launcher. The expected decision pin must arrive from Owner.

    No caller-supplied JSON is treated as an authenticating source on its own.
    No admission flags are set even when actual guarded execution later returns.
    """
    _need(type(package) is LaunchPackage and package.status=='PREPARED_NO_RUN_DECISION','UNUSED_LAUNCH_PACKAGE_REQUIRED')
    package.status='ATTEMPTED'
    c=package.contract;a=package.module.attempts
    audit_state=dict(done=False,failure=None)
    def final_audit():
        if audit_state['done']:
            _need(audit_state['failure'] is None,'ORIGINAL_FINAL_ASSET_AUDIT_PREVIOUSLY_FAILED')
            return
        audit_state['done']=True
        try:
            if package.files.snapshot()['status']=='ACTIVE':package.files.finish()
            _need(final_original_audit() is None,'ORIGINAL_FINAL_ASSET_AUDIT_FAILED')
        except BaseException as error:
            audit_state['failure']=type(error).__name__+':'+str(error);raise
    try:
        package.check();c.check()
        _need(callable(final_original_audit) and final_original_audit() is None,'EXPLICIT_ORIGINAL_ASSET_AUDIT_REQUIRED')
        package.files.begin()
        a.reserve_first_return_attempt(c,decision_raw=decision_raw,expected_decision_sha256=expected_decision_sha256)
        package.decision_sha256=expected_decision_sha256
        a.consume_first_return_saved_inputs(c)
        counters=a.policy.counters
        c.counter.attempt('worker',identity=c.identity,sample=counters.CounterSample(0,0))
        lifecycle=native_backend_module.lifecycle
        plan=lifecycle.prepare_worker_lifecycle(c.counter,c.identity,worker_declaration_sha256=_sha(package.declaration_raw),
                                                cleanup_wait_ms=json.loads(c.contract_json)['cleanup_wait_ms'])
        native=native_backend_module.prepare_native_worker_backend(plan,package.declaration_raw,allowed_root=package.working,
                                                                  first_return_attempt=c)
        server_holder={}
        def failed(error):
            try:final_audit()
            finally:package.files.fail(error)
        def service(endpoint,resources):
            package.check()
            context=package.module.bootstrap.prepare_first_return_bootstrap_context(c,capsule_attempt_sha256=native._state.attempt_sha256)
            ctx=json.loads(context);d=json.loads(c.contract_json)
            bindings={k:d[k] for k in ('scope_sha256','original_packet_sha256','counter_identity','capsule_sha256',
                                      'worker_declaration_sha256','output_allocation_sha256')}
            bindings.update(startup_packet_sha256=_sha(package.packet_raw),contract_sha256=_sha(c.contract_json),
                context_sha256=_sha(context),decision_sha256=ctx['decision_sha256'],fixed_attempt_sha256=ctx['fixed_attempt_sha256'],
                capsule_attempt_sha256=ctx['capsule_attempt_sha256'])
            boot=dict(schema='CH5_PARENT_WORKER_BOOT_V1',bindings=bindings,entry=json.loads(package.entry_raw),
                environment_sha256=_sha(package.environment_raw),file_manifest_sha256=_sha(package.files.manifest_raw))
            def finished(raw,record):
                return channel_module.validate_child_result(raw,record,contract_raw=c.contract_json,target=c.output_target,
                    np=package.source_preparation.session.worker_entry.roots['np'],parent_output_budget=package.parent_budget,
                    origin_loader=a.outputs.load_bound_origin_output,final_file_audit=final_audit)
            def boundary(kind,record,evidence):
                package.check()
                _need(package.status=='ATTEMPTED','ACTIVE_PARENT_LAUNCH_REQUIRED')
            server=channel_module.ParentWorkerChannel(boot,nonce=secrets.token_hex(32),parent_pid=os.getpid(),
                deadline_ns=plan._attempt.started_ns+d['limits']['wall_clock_seconds']*1_000_000_000,max_messages=256,
                verify_peer=backend.verify_peer,verify_boundary=boundary,finish=finished,fail=failed)
            server_holder['server']=server
            return server.serve(endpoint,resources)
        backend=supervisor.ChannelLifecycleBackend(native,pipe_module=pipe_module,service=service,max_frame_bytes=4*1024*1024,
            max_wire_bytes=pipe_module.output_channel_headroom(package.allocation_raw))
        result=supervisor._execute_parent_worker_channel(backend,lifecycle=lifecycle,output_budget=package.parent_budget)
        try:final_audit()
        except BaseException:
            result['status']='STOPPED';result['parent_final_audit_failure']=audit_state['failure']
        try:
            package.parent_budget.event('supervisor_log',dict(event='PARENT_FINAL_ASSET_AUDIT',
                failure=audit_state['failure'],channel_status=result['status']))
        except BaseException as error:
            result['status']='STOPPED';result['parent_final_log_failure']=type(error).__name__+':'+str(error)
        package.status=result['status']
        result['parent_channel']=None if 'server' not in server_holder else server_holder['server'].snapshot()
        return result
    except BaseException as error:
        package.status='STOPPED'
        try:final_audit()
        except BaseException:pass  # preserve the primary failure; audit_state retains the second error
        package.files.fail(error);raise
