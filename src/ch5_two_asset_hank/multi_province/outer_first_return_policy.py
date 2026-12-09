"""Bind adopted first-return rules to pending admission metadata, never a run grant.

The externally pinned JSON is declared Owner metadata, not authentication or a
finite permission. Original saved evidence and runtime/scientific flags stay
unchanged; no consumer gate, backend, loader, file or ledger is activated here.
"""
import hashlib
from math import isfinite
from pathlib import PurePosixPath
import re
import struct

from . import outer_counter_replay as counters
from . import outer_ha_blackbox_executor as executor

SCHEMA='CH5_FIRST_RETURN_OWNER_POLICY_ADOPTION_V1'
FALSE_FLAGS=('producer_invocation_verified','scoped_consumption_permission_active','consumer_ready',
    'runtime_admitted','scientific_acceptance','formal_ha_accepted','FORMAL_SOURCE_FREEZE',
    'Results','model_activation','REAL_GE','live_counts_enforced','complete_byte_accounting')
RULES=('saved_lineage_scoped_consumption_allowed','first_return_evidence_only',
    'strict_reference_precondition_deferred','strict_thresholds_precondition_deferred',
    'complete_native_count_precondition_deferred','actual_process_protection_required',
    'trusted_finite_consumption_required','final_run_package_separate_approval_required')
SCOPE_FIELDS={'origin','origin_index','province_order','generated_after_iteration','entering_iteration',
    'grid_shape','actual_grid_sha256','candidate_original_packet_sha256','prospective_target_returns',
    'target_count_is_not_budget','execute_B','full_outer_batch','automatic_retry'}
FIELDS={'schema','date','owner_quote','selected_option','policy_adopted','proposal','scope','rules',
    'actual_limits','strict_reference','strict_thresholds','actual_owner_run_decision','new_run_budget',*FALSE_FLAGS}
DEFERRED=('complete effective-return/native and byte-accounting coverage',
    'strict scientific reference and acceptance thresholds')


def _require(condition,reason):
    if not condition:raise ValueError(reason)


def _sha(raw):return hashlib.sha256(raw).hexdigest()

def _digest(value):return type(value) is str and re.fullmatch('[0-9a-f]{64}',value) is not None


def _policy(raw,expected_sha256):
    _require(type(raw) is bytes and _digest(expected_sha256) and _sha(raw)==expected_sha256,
        'POLICY_EXTERNAL_PIN_MISMATCH')
    d=executor.decode_saved_json(raw)
    _require(type(d) is dict and set(d)==FIELDS and d['schema']==SCHEMA
        and d['selected_option']=='A' and d['policy_adopted'] is True,
        'EXACT_ADOPTED_FIRST_RETURN_A_POLICY_REQUIRED')
    _require(all(d[k] is False for k in FALSE_FLAGS),'POLICY_IS_NOT_RUNTIME_QUALIFICATION')
    _require(type(d['actual_limits']) is dict and set(d['actual_limits'])==set(counters.LIMIT_KEYS)
        and all(v is None for v in d['actual_limits'].values())
        and type(d['new_run_budget']) is int and d['new_run_budget']==0
        and all(d[k] is None for k in ('strict_reference','strict_thresholds','actual_owner_run_decision')),
        'POLICY_CANNOT_ISSUE_RUN_BUDGET')
    _require(type(d['date']) is str and re.fullmatch('[0-9]{4}-[0-9]{2}-[0-9]{2}',d['date']) is not None
        and type(d['owner_quote']) is str and 0<len(d['owner_quote'])<=4096,
        'OWNER_POLICY_METADATA_REQUIRED')
    p=d['proposal']
    _require(type(p) is dict and set(p)=={'path','bytes','sha256'} and type(p['path']) is str,
        'POLICY_PROPOSAL_REFERENCE_REQUIRED')
    path=PurePosixPath(p['path'])
    _require(not path.is_absolute() and path.as_posix()==p['path'] and path.suffix=='.json'
        and not any(x in p['path'] for x in ('\\',':','\0')) and '..' not in path.parts
        and type(p['bytes']) is int and p['bytes']>0 and _digest(p['sha256']),
        'POLICY_PROPOSAL_REFERENCE_REQUIRED')
    _require(type(d['rules']) is dict and set(d['rules'])==set(RULES)
        and all(d['rules'][k] is True for k in RULES),'EXACT_ADOPTED_FIRST_RETURN_RULES_REQUIRED')
    s=d['scope']
    _require(type(s) is dict and set(s)==SCOPE_FIELDS and s['origin']=='A'
        and type(s['origin_index']) is int and s['origin_index']==0
        and s['province_order']==['A','B']
        and type(s['generated_after_iteration']) is int and s['generated_after_iteration']==1
        and type(s['entering_iteration']) is int and s['entering_iteration']==2
        and type(s['grid_shape']) is list and s['grid_shape']==[20,20,2]
        and all(type(n) is int for n in s['grid_shape'])
        and type(s['prospective_target_returns']) is int and s['prospective_target_returns']==1
        and s['target_count_is_not_budget'] is True
        and all(s[k] is False for k in ('execute_B','full_outer_batch','automatic_retry'))
        and _digest(s['actual_grid_sha256']) and _digest(s['candidate_original_packet_sha256']),
        'EXACT_A_ZERO_ROUND2_SCOPE_REQUIRED')
    return d


def _same_float(value,other):
    return type(value) is float and isfinite(value) and struct.pack('!d',value)==struct.pack('!d',other)


def prepare_first_return_policy_binding(plan,*,policy_raw,expected_policy_sha256,original_packet):
    """Bind adopted rules to a saved A plan without issuing consumption/runtime authority."""
    d=_policy(policy_raw,expected_policy_sha256);scope=d['scope']
    _require(type(plan) is executor.PreparedOriginExecution,'EXACT_PENDING_ORIGIN_PLAN_REQUIRED')
    checked=executor.prepare_origin_execution(plan.binding,plan.request,plan.source_plan)
    _require(checked.execution_sha256==plan.execution_sha256,'FIRST_RETURN_PLAN_IDENTITY_CHANGED')
    request=plan.request;context=request.context
    _require(type(request.origin_index) is int and request.origin_index==0
        and context.province_order==('A','B') and context.entering_iteration==2
        and context.grid_shape==(20,20,2) and context.grid_axes==('b','a','z')
        and context.grid_sha256==scope['actual_grid_sha256'],'FIRST_RETURN_PLAN_SCOPE_MISMATCH')
    _require(type(original_packet) is bytes and _sha(original_packet)==scope['candidate_original_packet_sha256'],
        'FIRST_RETURN_ORIGINAL_PACKET_PIN_MISMATCH')
    packet=executor.decode_saved_json(original_packet)
    _require(type(packet) is dict and type(packet.get('state')) is dict,'FIRST_RETURN_PACKET_VALUE_OR_LINEAGE_MISMATCH')
    state=packet['state'];inputs=request.inputs
    _require(packet.get('origin')=='A' and type(packet.get('origin_index')) is int and packet['origin_index']==0
        and packet.get('province_order')==['A','B'] and type(packet.get('generated_after_iteration')) is int
        and packet['generated_after_iteration']==1 and type(packet.get('entering_iteration')) is int and packet['entering_iteration']==2
        and packet.get('producer_context_id')==context.context_id
        and packet.get('source_bundle_identity')==context.source_bundle_sha256
        and packet.get('entering_snapshot_sha256')==context.snapshot_sha256
        and executor._canonical(packet.get('entering_snapshot'))==plan.binding.entering_snapshot
        and all(k in state and _same_float(state[k],v) for k,v in
            (('rah',inputs.r_a),('rb',inputs.r_b),('Tt',request.transfer_income),('rb_gap',request.borrowing_rate_gap)))
        and _same_float(packet.get('effective_net_wage'),inputs.wages[0])
        and type(packet.get('labor_weights')) is list and len(packet['labor_weights'])==1
        and _same_float(packet['labor_weights'][0],inputs.labor_weights[0]),
        'FIRST_RETURN_PACKET_VALUE_OR_LINEAGE_MISMATCH')
    return dict(policy_adopted=True,selected_option='A',owner_policy_sha256=expected_policy_sha256,
        original_packet_sha256=_sha(original_packet),actual_grid_sha256=context.grid_sha256,
        saved_lineage_scoped_consumption_rule_adopted=True,first_return_evidence_only=True,
        strict_reference_precondition_deferred=True,strict_thresholds_precondition_deferred=True,
        complete_native_count_precondition_deferred=True,scope_checked_against_packet_and_original_plan=True,
        producer_invocation_verified=False,scoped_consumption_permission_active=False,
        policy_is_not_run_authority=True,final_protected_run_package_and_finite_decision_required=True)


def annotate_first_return_admission(raw,plan,*,policy_raw,expected_policy_sha256,original_packet):
    """Partition pending obligations; preserve false qualification flags and null budgets."""
    policy=prepare_first_return_policy_binding(plan,policy_raw=policy_raw,
        expected_policy_sha256=expected_policy_sha256,original_packet=original_packet)
    context=plan.request.context
    base=executor.decode_saved_json(raw)
    _require(type(base) is dict and base.get('scope')=='PENDING_WORKER_ADMISSION_REQUEST_NOT_OWNER_PERMISSION'
        and all(base.get(k) is False for k in counters.FALSE_FLAGS)
        and base.get('new_scientific_run_budget')==0
        and type(base.get('actual_limits')) is dict and set(base['actual_limits'])==set(counters.LIMIT_KEYS)
        and all(v is None for v in base['actual_limits'].values()),'EXACT_UNADMITTED_WORKER_REQUEST_REQUIRED')
    identity=base.get('declared_counter_identity')
    _require(type(identity) is dict and identity.get('context_id')==context.context_id
        and type(identity.get('origin_index')) is int and identity['origin_index']==0
        and identity.get('execution_sha256')==plan.execution_sha256
        and identity.get('source_manifest_sha256')==_sha(plan.source_plan)
        and identity.get('binding_sha256')==plan.binding.binding_sha256
        and identity.get('grid_sha256')==context.grid_sha256,'FIRST_RETURN_COUNTER_PLAN_MISMATCH')
    missing=base.get('missing_artifacts')
    _require(type(missing) is list and all(x in missing for x in DEFERRED),
        'FIRST_RETURN_ORIGINAL_OBLIGATION_LIST_REQUIRED')
    base['missing_artifacts']=[x for x in missing if x not in DEFERRED]
    base['deferred_acceptance_obligations']=list(DEFERRED)
    base['later_scientific_owner_decisions']=base['owner_decisions_required'][:-1]
    base['owner_decisions_required']=base['owner_decisions_required'][-1:]
    base['first_return_policy']=policy
    return executor._canonical(base)


def prepare_first_return_counter_replay(plan,identity,limits,*,event_limit,
        policy_raw,expected_policy_sha256,original_packet):
    """Prepare partial synthetic declarations for the adopted A scope, without dispatch.

    Six positive protection limits remain mandatory. Nine deferred limits are
    explicitly unenforced; any observed totals only count supplied declarations.
    Neither the profile nor its counters approve proposed limits for a real run.
    """
    policy=prepare_first_return_policy_binding(plan,policy_raw=policy_raw,
        expected_policy_sha256=expected_policy_sha256,original_packet=original_packet)
    counters._identity_bytes(identity)
    context=plan.request.context
    _require(identity.context_id==context.context_id and identity.origin_index==0
        and identity.execution_sha256==plan.execution_sha256
        and identity.source_manifest_sha256==_sha(plan.source_plan)
        and identity.binding_sha256==plan.binding.binding_sha256
        and identity.grid_sha256==context.grid_sha256,'FIRST_RETURN_COUNTER_PLAN_MISMATCH')
    return counters._prepare_first_return_replay(identity,limits,event_limit=event_limit,
        policy_binding_sha256=_sha(executor._canonical(policy)))
