"""Current-thread neutral call observer; never a scientific run capability.

Python code/global identity and exact C-object/caller identity are observed before
body admission. A profile callback exception disables CPython profiling: the fixed
caller must leave the context immediately; invoke() and context exit enforce STOP.
This is not a sandbox against arbitrary hostile code in the same interpreter.
"""
from dataclasses import dataclass
import hashlib
import json
import marshal
import os
from pathlib import Path
import re
import stat
import sys
import threading
import types

class ObserverBlocked(ValueError):pass
class ObservedStop(BaseException):pass

def _require(ok,code):
    if not ok:raise ObserverBlocked(code)

def _name(value):return type(value) is str and re.fullmatch('[a-z][a-z0-9_]{0,63}',value)

def _safe(path):
    _require(path.is_absolute() and '..' not in path.parts,'ABSOLUTE_EXACT_PATH_REQUIRED')
    for p in [path,*path.parents]:
        try:s=p.lstat()
        except FileNotFoundError:continue
        _require(not stat.S_ISLNK(s.st_mode) and not getattr(s,'st_file_attributes',0)&0x400,'REPARSE_STOP')

def _function(fn):_require(type(fn) is types.FunctionType,'EXACT_PYTHON_FUNCTION_REQUIRED')

# Largest reviewed binding for the fixed 2-province/80000-policy diagnostic:
# (1 + 7*80000) validations * 2*(2+1) nested-generator entries.
MAX_BINDING_LIMIT=3360006
def _limit(value):_require(type(value) is int and 0<=value<=MAX_BINDING_LIMIT,'INVALID_LIMIT')

@dataclass(frozen=True)
class PythonBinding:
    name:str
    function:object
    limit:int
    phase:str='fixture'
    durable_entry:bool=False
    def __post_init__(self):
        _require(_name(self.name) and _name(self.phase) and type(self.durable_entry) is bool,'INVALID_BINDING')
        _function(self.function);_limit(self.limit)

@dataclass(frozen=True)
class NativeBinding:
    name:str
    function:object
    caller:object
    limit:int
    phase:str='fixture'
    def __post_init__(self):
        _require(_name(self.name) and _name(self.phase),'INVALID_BINDING')
        _require(type(self.function) in (types.BuiltinFunctionType,types.BuiltinMethodType),'EXACT_NATIVE_FUNCTION_REQUIRED')
        _function(self.caller);_limit(self.limit)

@dataclass(frozen=True)
class ProgressBinding:
    phase:str
    call_name:str
    return_name:str
    call_stride:int
    callback:object
    def __post_init__(self):
        _require(all(_name(x) for x in (self.phase,self.call_name,self.return_name)),'INVALID_PROGRESS_BINDING')
        _require(type(self.call_stride) is int and 1<=self.call_stride<=80000,'INVALID_PROGRESS_STRIDE')
        _require(type(self.callback) in (types.FunctionType,types.MethodType),'EXACT_PROGRESS_CALLBACK_REQUIRED')

class CallObserver:
    def __init__(self,evidence_root,intent_id,python_bindings,native_bindings,*,phases=('fixture',),progress=None):
        _require(type(intent_id) is str and re.fullmatch('[A-Za-z0-9_-]{1,100}',intent_id),'INVALID_INTENT')
        _require(type(phases) is tuple and phases and all(_name(p) for p in phases) and len(set(phases))==len(phases),'INVALID_PHASES')
        _require(type(python_bindings) is tuple and type(native_bindings) is tuple,'TUPLE_BINDINGS_REQUIRED')
        self._py={};self._native={};self._watched=set();self._rules={};self._native_objects={}
        for binding in python_bindings+native_bindings:
            _require(type(binding) in (PythonBinding,NativeBinding) and binding.phase in phases,'INVALID_BINDING')
            label=binding.phase+':'+binding.name;_require(label not in self._rules,'DUPLICATE_BINDING')
            self._rules[label]=binding
            if type(binding) is PythonBinding:
                fn=binding.function;key=(id(fn.__code__),id(fn.__globals__),binding.phase)
                _require(key not in self._py,'DUPLICATE_CODE_BINDING');self._py[key]=label
                self._watched.add(os.path.normcase(fn.__code__.co_filename))
            else:
                fn=binding.caller;key=(id(binding.function),id(fn.__code__),id(fn.__globals__),binding.phase)
                _require(key not in self._native,'DUPLICATE_NATIVE_BINDING');self._native[key]=label
                self._native_objects[id(binding.function)]=binding.function
        _require(bool(self._rules),'NO_BINDINGS')
        self._progress=progress;self._progress_call=None;self._progress_return=None
        if progress is not None:
            _require(type(progress) is ProgressBinding,'INVALID_PROGRESS_BINDING')
            self._progress_call=progress.phase+':'+progress.call_name
            self._progress_return=progress.phase+':'+progress.return_name
            _require(all(k in self._rules and type(self._rules[k]) is PythonBinding
                         for k in (self._progress_call,self._progress_return)),'UNBOUND_PROGRESS_TARGET')
            _require(self._rules[self._progress_call].limit>=progress.call_stride,'PROGRESS_STRIDE_EXCEEDS_CALL_BUDGET')
        self._root=Path(evidence_root);_safe(self._root);_require(self._root.is_dir(),'EVIDENCE_ROOT_REQUIRED')
        repo=Path(__file__).absolute().parents[3]
        _require(self._root!=repo and repo not in self._root.parents,'EVIDENCE_OUTSIDE_SOURCE_REQUIRED')
        self._target=self._root/intent_id;self._intent=intent_id;self._phases=phases;self._phase_index=0
        self._attempted={k:0 for k in self._rules};self._admitted={k:0 for k in self._rules}
        self._returns={k:0 for k in self._rules};self._open={};self._state='NEW';self._used=False
        self._callback=self._profile;self._thread=None;self._log=None;self._sequence=0

    def snapshot(self):
        return {'state':self._state,'phase':self._phases[self._phase_index],
            'attempted':dict(self._attempted),'admitted':dict(self._admitted),
            'profile_return_events_not_success':dict(self._returns),
            'scope':'CURRENT_THREAD_NEUTRAL_ENGINEERING_ONLY','scientific_run_authorized':False,
            'runtime_ready_for_ha':False,'scientific_acceptance':False}

    def _record(self,event,**values):
        self._sequence+=1
        row={'sequence':self._sequence,'event':event,**values}
        self._log.write(json.dumps(row,sort_keys=True,separators=(',',':'))+'\n')
        self._log.flush();os.fsync(self._log.fileno())

    def _deny(self,reason):
        self._state='STOPPED'
        if self._log is not None:self._record('STOP',reason=reason,counts=self.snapshot())
        raise ObservedStop(reason)

    def __enter__(self):
        _require(not self._used,'OBSERVER_NOT_REUSABLE');self._used=True
        _require(sys.getprofile() is None,'EXISTING_PROFILE_CONFLICT')
        _safe(self._target);_require(not self._target.exists(),'INTENT_ALREADY_EXISTS')
        try:self._target.mkdir(exist_ok=False)
        except FileExistsError as exc:raise ObserverBlocked('INTENT_ALREADY_EXISTS') from exc
        header=[]
        for label,b in self._rules.items():
            fn=b.function if type(b) is PythonBinding else b.caller
            header.append({'label':label,'limit':b.limit,'kind':'python' if type(b) is PythonBinding else 'native',
                'caller_or_python_code_sha256':hashlib.sha256(marshal.dumps(fn.__code__)).hexdigest()})
        with (self._target/'CLAIM.json').open('x',encoding='utf-8') as f:
            json.dump({'intent':self._intent,'scope':'NON_SCIENTIFIC_OBSERVER_FIXTURE','bindings':header},f)
            f.flush();os.fsync(f.fileno())
        self._log=(self._target/'EVENTS.jsonl').open('x',encoding='utf-8')
        self._thread=threading.get_ident();self._state='ACTIVE';self._record('START',counts=self.snapshot())
        sys.setprofile(self._callback)
        return self

    def _admit(self,label):
        self._attempted[label]+=1
        binding=self._rules[label]
        if self._attempted[label]>binding.limit:self._deny('ENTRY_LIMIT_EXCEEDED:'+label)
        self._admitted[label]+=1
        if type(binding) is PythonBinding and binding.durable_entry:self._record('ENTRY',label=label,counts=self.snapshot())

    def _profile(self,frame,event,arg):
        if self._state!='ACTIVE':return
        phase=self._phases[self._phase_index]
        if event=='call':
            key=(id(frame.f_code),id(frame.f_globals),phase);label=self._py.get(key)
            if label is not None:
                self._admit(label);self._open[id(frame)]=label
                if label==self._progress_call and (self._admitted[label]-1)%self._progress.call_stride==0:
                    self._progress.callback(label,frame,None)
            elif os.path.normcase(frame.f_code.co_filename) in self._watched:
                self._deny('UNDECLARED_PYTHON_CODE_OR_PHASE')
        elif event=='return':
            label=self._open.pop(id(frame),None)
            if label is not None:
                self._returns[label]+=1
                if label==self._progress_return:self._progress.callback(label,frame,arg)
        elif event=='c_call' and id(arg) in self._native_objects:
            key=(id(arg),id(frame.f_code),id(frame.f_globals),phase);label=self._native.get(key)
            if label is not None:self._admit(label)
            elif os.path.normcase(frame.f_code.co_filename) in self._watched:
                self._deny('UNDECLARED_NATIVE_CALLER_OR_PHASE')

    def _active(self):
        if self._state!='ACTIVE':raise ObservedStop('OBSERVER_CLOSED')
        if threading.get_ident()!=self._thread:self._deny('WRONG_THREAD')
        if sys.getprofile() is not self._callback:self._deny('PROFILE_LOST')

    def invoke(self,fn,*args,**kwargs):
        self._active();_function(fn)
        key=(id(fn.__code__),id(fn.__globals__),self._phases[self._phase_index])
        if key not in self._py:self._deny('UNBOUND_INVOCATION')
        return fn(*args,**kwargs)

    def advance(self,phase):
        self._active()
        if self._phase_index+1>=len(self._phases) or phase!=self._phases[self._phase_index+1]:self._deny('PHASE_ORDER_MISMATCH')
        self._record('CHECKPOINT',counts=self.snapshot());self._phase_index+=1
        self._record('PHASE',counts=self.snapshot())

    def __exit__(self,kind,value,tb):
        hook_lost=sys.getprofile() is not self._callback
        if not hook_lost:sys.setprofile(None)
        was_stopped=self._state=='STOPPED'
        incomplete=self._phase_index!=len(self._phases)-1
        self._state='STOPPED' if kind is not None or was_stopped or hook_lost or incomplete else 'COMPLETE'
        try:self._record('TERMINAL',exception_type=kind.__name__ if kind else None,hook_lost=hook_lost,incomplete_phases=incomplete,counts=self.snapshot())
        finally:self._log.close();self._log=None
        if kind is None and (was_stopped or hook_lost or incomplete):raise ObservedStop('STOP_PROFILE_LOST_OR_INCOMPLETE_PHASES')
        return False
