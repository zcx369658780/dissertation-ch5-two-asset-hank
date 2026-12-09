"""Dormant verified-byte module binding; public execution always refuses.

Tests execute only newly created toy files through the private primitive.
This is not a sandbox, complete dependency loader, runtime admission factory,
scientific environment check, or proof of unchanged mutable global state.
"""
from dataclasses import dataclass, field
import hashlib
import importlib.util
import json
import struct
import sys
from types import BuiltinFunctionType, CodeType, FunctionType, MappingProxyType, ModuleType

from .outer_runtime_guards import VerifiedSourceBytes, _value

FALSE_FLAGS=('runtime_admitted','consumer_ready','scientific_acceptance','FORMAL_SOURCE_FREEZE',
    'formal_ha_accepted','Results','model_activation','REAL_GE','complete_module_dependency_closure')


def _require(ok,reason):
    if not ok:raise ValueError(reason)


def _sha(raw):return hashlib.sha256(raw).hexdigest()
def _canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def _constant_token(value):
    kind=type(value)
    if kind is CodeType:return ('code',_code_token(value))
    if value is None or value is Ellipsis:return (kind.__name__,)
    if kind in (bool,int,str):return (kind.__name__,value)
    if kind is bytes:return ('bytes',value.hex())
    if kind is float:return ('float',struct.pack('!d',value).hex())
    if kind is complex:return ('complex',struct.pack('!dd',value.real,value.imag).hex())
    if kind is tuple:return ('tuple',tuple(_constant_token(x) for x in value))
    if kind is frozenset:return ('frozenset',sorted((_constant_token(x) for x in value),key=_canonical))
    raise ValueError('UNSUPPORTED_COMPILED_CONSTANT')


def _code_token(code):
    # marshal bytes can vary with Python reference sharing after execution.
    # Record immutable code fields directly; code object identity is also kept.
    fields=('co_argcount','co_posonlyargcount','co_kwonlyargcount','co_nlocals','co_stacksize',
        'co_flags','co_names','co_varnames','co_freevars','co_cellvars','co_filename',
        'co_name','co_qualname','co_firstlineno')
    result={key:getattr(code,key) for key in fields}
    result.update(co_code=code.co_code.hex(),co_linetable=code.co_linetable.hex(),
        co_exceptiontable=code.co_exceptiontable.hex(),co_consts=[_constant_token(v) for v in code.co_consts])
    return result


def _code_sha(code):return _sha(_canonical(_code_token(code)))
def _interpreter():return (sys.implementation.name,sys.implementation.cache_tag,tuple(sys.version_info[:3]),'CH5_CODE_STRUCTURE_V1')


@dataclass
class _ModuleAttempt:
    verified: object
    files: object
    code: object
    identity: tuple
    code_sha256: str
    interpreter: tuple
    status: str='PREPARED'
    module: object=None
    failure: object=None


@dataclass(frozen=True,init=False)
class PreparedSourceModule:
    verified: VerifiedSourceBytes
    source_path: str
    module_name: str
    code: object
    _attempt: _ModuleAttempt
    runtime_admitted: bool=field(default=False,init=False)
    consumer_ready: bool=field(default=False,init=False)
    scientific_acceptance: bool=field(default=False,init=False)
    FORMAL_SOURCE_FREEZE: bool=field(default=False,init=False)
    formal_ha_accepted: bool=field(default=False,init=False)
    Results: bool=field(default=False,init=False)
    model_activation: bool=field(default=False,init=False)
    REAL_GE: bool=field(default=False,init=False)
    complete_module_dependency_closure: bool=field(default=False,init=False)

    def __init__(self,*_args,**_kwargs):raise ValueError('SOURCE_MODULE_PREPARATION_FACTORY_REQUIRED')
    @property
    def status(self):return self._attempt.status
    @property
    def partial_module(self):return self._attempt.module
    @property
    def failure(self):return self._attempt.failure


def prepare_source_module(verified,source_path,module_name,*,expected_manifest_sha256):
    """Re-read pinned bytes and compile only, without module/body execution."""
    _require(type(verified) is VerifiedSourceBytes,'EXACT_VERIFIED_SOURCE_BYTES_REQUIRED')
    _require(type(expected_manifest_sha256) is str
             and verified.declaration_sha256==expected_manifest_sha256,'MODULE_MANIFEST_PIN_MISMATCH')
    checked=VerifiedSourceBytes.capture(verified.root,verified.declaration,expected_manifest_sha256)
    _require(dict(checked.files)==dict(verified.files),'UNVERIFIED_SOURCE_BYTES_REPLACED')
    _require(type(source_path) is str and source_path in checked.files,'MODULE_SOURCE_NOT_DECLARED')
    _require(type(module_name) is str and module_name.startswith('_ch5_verified_')
             and all(part.isidentifier() for part in module_name.split('.')),'PRIVATE_MODULE_NAMESPACE_REQUIRED')
    raw=checked.files[source_path]
    filename='ch5-verified://'+expected_manifest_sha256+'/'+source_path
    code=compile(raw,filename,'exec',dont_inherit=True,optimize=0)
    attempt=_ModuleAttempt(checked,checked.files,code,(source_path,module_name,expected_manifest_sha256,str(checked.root)),
        _code_sha(code),_interpreter())
    plan=object.__new__(PreparedSourceModule)
    for key,value in dict(verified=checked,source_path=source_path,module_name=module_name,
                         code=code,_attempt=attempt,**dict.fromkeys(FALSE_FLAGS,False)).items():
        object.__setattr__(plan,key,value)
    return plan


def _check_plan(plan):
    _require(type(plan) is PreparedSourceModule and all(getattr(plan,f) is False for f in FALSE_FLAGS),
             'SOURCE_PREPARATION_CANNOT_GRANT_QUALIFICATION')
    a=plan._attempt
    _require(plan.verified is a.verified and plan.verified.files is a.files
             and plan.code is a.code and type(plan.code) is CodeType
             and (plan.source_path,plan.module_name,plan.verified.declaration_sha256,str(plan.verified.root))==a.identity
             and _interpreter()==a.interpreter and _code_sha(plan.code)==a.code_sha256,
             'PREPARED_CODE_OR_SOURCE_IDENTITY_CHANGED')
    _require(_sha(plan.verified.declaration)==a.identity[2],'MODULE_MANIFEST_BYTES_CHANGED')
    plan.verified.check()


def execute_source_module(plan):
    """Deny before the private compiler-execution primitive is called."""
    _require(type(plan) is PreparedSourceModule,'EXACT_SOURCE_MODULE_PREPARATION_REQUIRED')
    raise ValueError('SOURCE_MODULE_RUNTIME_NOT_ADMITTED')


def _code_objects(code):
    found={id(code)}
    for item in code.co_consts:
        if type(item) is CodeType:found.update(_code_objects(item))
    return found


def _closure(fn):
    cells=[]
    for cell in fn.__closure__ or ():
        try:cells.append((cell,True,cell.cell_contents))
        except ValueError:cells.append((cell,False,None))
    return tuple(cells)


def _collect_bindings(module,code):
    references={};functions={};attested={};uncovered=[];visited=set();code_ids=_code_objects(code)
    def collect(mapping,prefix=''):
        for key,value in mapping.items():
            name=prefix+key
            if type(value) is FunctionType:
                references[name]=value
                own=id(value.__code__) in code_ids and value.__globals__ is module.__dict__
                defaults=_value((value.__defaults__,value.__kwdefaults__)) if own else None
                functions[name]=(value,value.__code__,value.__globals__,defaults,_closure(value))
                if own:attested[name]=value.__code__
                else:uncovered.append(name)
            elif type(value) in (staticmethod,classmethod):
                references[name]=value;collect({'__func__':value.__func__},name+'.')
            elif type(value) is property:
                references[name]=value
                collect({k:v for k,v in dict(fget=value.fget,fset=value.fset,fdel=value.fdel).items()
                         if v is not None},name+'.')
            elif isinstance(value,type):
                references[name]=value
                if value.__module__==module.__name__:
                    if id(value) not in visited:
                        visited.add(id(value));collect(vars(value),name+'.')
                else:uncovered.append(name)
            elif type(value) in (BuiltinFunctionType,ModuleType):
                references[name]=value;uncovered.append(name)
    collect(vars(module))
    return references,functions,attested,tuple(sorted(uncovered))


def _check_metadata(module,metadata):
    name,package,filename,spec=metadata
    _require(all(type(x) is str for x in (module.__name__,module.__package__,module.__file__,spec.name,spec.origin))
             and module.__name__==name and module.__package__==package and module.__file__==filename
             and module.__spec__ is spec and spec.name==name and spec.origin==filename
             and spec.loader is None and module.__loader__ is None,'MODULE_METADATA_CHANGED')


@dataclass(frozen=True)
class BoundSourceModule:
    plan: PreparedSourceModule
    module: ModuleType
    execution_code: object
    code_bindings: object
    receipt_json: bytes
    _references: object
    _functions: object
    _metadata: tuple
    runtime_admitted: bool=field(default=False,init=False)
    consumer_ready: bool=field(default=False,init=False)
    scientific_acceptance: bool=field(default=False,init=False)
    FORMAL_SOURCE_FREEZE: bool=field(default=False,init=False)
    formal_ha_accepted: bool=field(default=False,init=False)
    Results: bool=field(default=False,init=False)
    model_activation: bool=field(default=False,init=False)
    REAL_GE: bool=field(default=False,init=False)
    complete_module_dependency_closure: bool=field(default=False,init=False)

    def check(self):
        """Boundary check only, not continuous protection or global-state proof."""
        a=self.plan._attempt
        _require(a.status=='RETURNED','SOURCE_BINDING_TERMINAL_STOP:'+str(a.failure))
        try:
            _check_plan(self.plan)
            _require(all(getattr(self,f) is False for f in FALSE_FLAGS),'BOUND_MODULE_CANNOT_GRANT_QUALIFICATION')
            _require(sys.modules.get(self.plan.module_name) is self.module and a.module is self.module
                     and self.execution_code is a.code,'LOADED_MODULE_OR_ENTRY_CODE_REPLACED')
            _check_metadata(self.module,self._metadata)
            refs,functions,attested,_=_collect_bindings(self.module,self.execution_code)
            _require(refs.keys()==self._references.keys()
                     and all(value is self._references[k] for k,value in refs.items()),
                     'MODULE_CALLABLE_OR_CLASS_BINDING_CHANGED')
            _require(attested.keys()==self.code_bindings.keys(),'SOURCE_CALLABLE_COVERAGE_CHANGED')
            for name,(fn,code,globals_object,defaults,closure) in self._functions.items():
                current=functions[name]
                _require(current[0] is fn and current[1] is code and current[2] is globals_object
                         and current[3]==defaults,'FUNCTION_CODE_GLOBALS_OR_DEFAULTS_CHANGED')
                _require(len(current[4])==len(closure) and all(x[0] is y[0] and x[1]==y[1] and x[2] is y[2]
                         for x,y in zip(current[4],closure)),'FUNCTION_CLOSURE_BINDING_CHANGED')
        except Exception as error:
            a.status='STOPPED'
            if a.failure is None:a.failure=type(error).__name__+':'+str(error)
            raise


def _execute_prepared_module(plan,*,_initial_builtins=None):
    """Dormant future-worker primitive. This task invokes it only on toy files.

    It executes Python, provides no sandbox/authority, and never retries or
    deletes a partially registered module. The public entry refuses all plans.
    """
    _require(type(plan) is PreparedSourceModule,'EXACT_SOURCE_MODULE_PREPARATION_REQUIRED')
    a=plan._attempt
    _require(a.status=='PREPARED','SOURCE_MODULE_ATTEMPT_ALREADY_CONSUMED')
    a.status='ATTEMPTED'
    try:
        _check_plan(plan)
        _require(plan.module_name not in sys.modules,'MODULE_SLOT_ALREADY_EXISTS')
        spec=importlib.util.spec_from_loader(plan.module_name,loader=None,origin=plan.code.co_filename)
        module=importlib.util.module_from_spec(spec);module.__file__=plan.code.co_filename
        if _initial_builtins is not None:
            _require(type(_initial_builtins) is dict and callable(_initial_builtins.get('__import__')),
                     'EXPLICIT_MODULE_BUILTINS_MAPPING_REQUIRED')
            module.__dict__['__builtins__']=_initial_builtins
        metadata=(plan.module_name,plan.module_name.rpartition('.')[0],plan.code.co_filename,spec)
        a.module=module;sys.modules[plan.module_name]=module
        # This exact captured code object, compiled from verified memory, is used.
        exec(a.code,module.__dict__)
        _check_metadata(module,metadata);_check_plan(plan)
        refs,functions,attested,uncovered=_collect_bindings(module,a.code)
        receipt=_canonical(dict(scope='DORMANT_VERIFIED_SOURCE_BINDING_NOT_RUNTIME_ADMISSION',
            source_path=plan.source_path,module_name=plan.module_name,
            manifest_sha256=plan.verified.declaration_sha256,
            source_sha256=_sha(plan.verified.files[plan.source_path]),compiled_code_sha256=a.code_sha256,
            interpreter=a.interpreter,optimize=0,dont_inherit=True,
            direct_source_callable_names=sorted(attested),uncovered_binding_names=uncovered,
            entry_code_returned=True,**dict.fromkeys(FALSE_FLAGS,False)))
        bound=BoundSourceModule(plan,module,a.code,MappingProxyType(attested),receipt,
            MappingProxyType(refs),MappingProxyType(functions),metadata)
        a.status='RETURNED';bound.check()
        return bound
    except Exception as error:
        a.status='STOPPED'
        if a.failure is None:a.failure=type(error).__name__+':'+str(error)
        raise
