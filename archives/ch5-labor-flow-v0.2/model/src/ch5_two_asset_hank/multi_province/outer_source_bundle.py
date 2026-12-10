"""Dormant explicit DAG bundle: pinned sources, isolated packages and imports.

Public execution refuses all plans. Tests execute only new toy files. This
is not a sandbox, cycle-capable Python package loader, native qualification,
complete dependency observer or scientific/runtime permission factory.
"""
import ast
import builtins
from dataclasses import dataclass, field
import importlib.util
import sys
from types import MappingProxyType, ModuleType

from . import outer_source_module_binding as bindings


def _require(ok,code):
    if not ok:raise ValueError(code)


@dataclass
class _BundleAttempt:
    key: bytes
    verified: object
    paths: object
    plans: object
    externals: object
    files: object
    external_registry: dict
    status: str='PREPARED'
    failure: object=None
    packages: dict=field(default_factory=dict)
    package_base: dict=field(default_factory=dict)
    bound: dict=field(default_factory=dict)
    builtins_maps: dict=field(default_factory=dict)
    builtins_refs: dict=field(default_factory=dict)
    events: list=field(default_factory=list)
    importer: object=None
    importer_code: object=None
    import_observer: object=None
    observer_callbacks: tuple=()
    observer_codes: tuple=()
    observer_failure: object=None


@dataclass(frozen=True,init=False)
class PreparedSourceBundle:
    verified: object
    module_paths: object
    module_plans: object
    namespace: str
    external_modules: object
    packages: tuple
    order: tuple
    dependencies: object
    aliases: tuple
    deferred: tuple
    import_event_limit: int
    _attempt: _BundleAttempt
    runtime_admitted: bool=field(default=False,init=False)
    consumer_ready: bool=field(default=False,init=False)
    scientific_acceptance: bool=field(default=False,init=False)
    FORMAL_SOURCE_FREEZE: bool=field(default=False,init=False)
    formal_ha_accepted: bool=field(default=False,init=False)
    Results: bool=field(default=False,init=False)
    model_activation: bool=field(default=False,init=False)
    REAL_GE: bool=field(default=False,init=False)
    complete_module_dependency_closure: bool=field(default=False,init=False)

    def __init__(self,*_a,**_kw):raise ValueError('SOURCE_BUNDLE_FACTORY_REQUIRED')
    @property
    def status(self):return self._attempt.status
    @property
    def failure(self):return self._attempt.failure
    @property
    def partial_modules(self):
        return MappingProxyType({k:p.partial_module for k,p in self.module_plans.items() if p.partial_module is not None})


def _key(plan):
    return bindings._canonical(dict(root=str(plan.verified.root),manifest_sha256=plan.verified.declaration_sha256,
        namespace=plan.namespace,paths=dict(plan.module_paths),packages=plan.packages,order=plan.order,
        dependencies=dict(plan.dependencies),aliases=plan.aliases,deferred=plan.deferred,
        external_names=sorted(plan.external_modules),import_event_limit=plan.import_event_limit))


def _resolve(namespace,modules,packages,externals,requester,name,level):
    if level:
        target=importlib.util.resolve_name('.'*level+name,requester.rpartition('.')[0])
        _require(target==namespace or target.startswith(namespace+'.'),'RELATIVE_IMPORT_OUTSIDE_BUNDLE')
        _require(target in modules or target in packages,'UNDECLARED_INTERNAL_MODULE')
        return 'internal',target
    candidate=namespace+'.'+name
    if candidate in modules or candidate in packages:return 'internal',candidate
    _require(name in externals,'UNDECLARED_EXTERNAL_MODULE')
    return 'external',name


def prepare_source_bundle(verified,module_paths,namespace,*,external_modules,expected_manifest_sha256,import_event_limit):
    """Check a complete explicit mapping and static DAG before compiling toys."""
    _require(type(verified) is bindings.VerifiedSourceBytes,'EXACT_VERIFIED_SOURCE_BYTES_REQUIRED')
    _require(type(import_event_limit) is int and import_event_limit>=0,'EXPLICIT_NONNEGATIVE_IMPORT_EVENT_LIMIT_REQUIRED')
    checked=bindings.VerifiedSourceBytes.capture(verified.root,verified.declaration,expected_manifest_sha256)
    _require(verified.declaration_sha256==expected_manifest_sha256 and dict(verified.files)==dict(checked.files),
             'BUNDLE_MANIFEST_OR_BYTES_CHANGED')
    _require(type(namespace) is str and namespace.isidentifier() and namespace.startswith('_ch5_verified_'),
             'EXPLICIT_PRIVATE_BUNDLE_NAMESPACE_REQUIRED')
    _require(type(module_paths) is dict and bool(module_paths) and all(type(k) is str
             and all(p.isidentifier() for p in k.split('.')) and type(v) is str for k,v in module_paths.items()),
             'EXPLICIT_MODULE_PATH_MAPPING_REQUIRED')
    _require(len(set(module_paths.values()))==len(module_paths) and set(module_paths.values())==set(checked.files),
             'EVERY_DECLARED_SOURCE_MUST_MAP_ONCE')
    _require(all(not p.endswith('/__init__.py') for p in module_paths.values()),'SOURCE_PACKAGE_INITIALIZERS_UNSUPPORTED')
    _require(type(external_modules) is dict and all(type(k) is str and all(p.isidentifier() for p in k.split('.'))
             and type(v) is ModuleType and v.__name__==k for k,v in external_modules.items()),
             'EXPLICIT_EXTERNAL_MODULE_OBJECTS_REQUIRED')
    full={namespace+'.'+k:k for k in module_paths};packages={namespace}
    for name in full:
        parent=name.rpartition('.')[0]
        while parent:
            _require(parent not in full,'MODULE_AS_PACKAGE_PARENT_UNSUPPORTED')
            packages.add(parent)
            if parent==namespace:break
            parent=parent.rpartition('.')[0]
    deps={k:set() for k in module_paths};aliases=[];deferred=[]
    for logical,path in sorted(module_paths.items()):
        tree=ast.parse(checked.files[path]);top={id(n) for n in tree.body};requester=namespace+'.'+logical
        parents={id(child):parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
        def deferred_execution(node):
            parent=parents.get(id(node))
            while parent is not None:
                if isinstance(parent,(ast.FunctionDef,ast.AsyncFunctionDef,ast.Lambda)):return True
                parent=parents.get(id(parent))
            return False
        for node in ast.walk(tree):
            if not isinstance(node,(ast.Import,ast.ImportFrom)):continue
            late=deferred_execution(node)
            entries=[(a.name,a.asname,None) for a in node.names] if isinstance(node,ast.Import) else [(node.module or '',None,node.names)]
            for name,asname,from_names in entries:
                level=node.level if isinstance(node,ast.ImportFrom) else 0
                kind,target=_resolve(namespace,full,packages,external_modules,requester,name,level)
                if kind=='internal' and target in full and not late:deps[logical].add(full[target])
                if from_names is None:
                    bind=asname or name.split('.')[0]
                    alias_target=target if asname else (namespace+'.'+name.split('.')[0] if kind=='internal' else name.split('.')[0])
                    _require(alias_target in full or alias_target in packages or alias_target in external_modules,
                             'UNDECLARED_IMPORT_PARENT_MODULE')
                    records=[dict(requester=logical,bind=bind,kind=kind,target=alias_target,attribute=None)]
                else:
                    records=[]
                    for a in from_names:
                        _require(a.name!='*','WILDCARD_IMPORT_UNSUPPORTED')
                        child=target+'.'+a.name
                        if kind=='internal' and target in packages:
                            _require(child in full or child in packages,'UNDECLARED_INTERNAL_MODULE')
                            if child in full and not late:deps[logical].add(full[child])
                        records.append(dict(requester=logical,bind=a.asname or a.name,kind=kind,target=target,attribute=a.name))
                if id(node) in top:aliases.extend(records)
                else:deferred.append(dict(path=path,line=node.lineno,requester=logical,target=target,kind=kind,
                    function_body_deferred=late,initial_alias_binding_unchecked=True))
    order=[];visiting=set();done=set()
    def visit(name):
        _require(name not in visiting,'STATIC_DEPENDENCY_CYCLE')
        if name in done:return
        visiting.add(name)
        for child in sorted(deps[name]):visit(child)
        visiting.remove(name);done.add(name);order.append(name)
    for name in sorted(module_paths):visit(name)
    # No bytecode compilation occurs until all static structural checks pass.
    plans={k:bindings.prepare_source_module(checked,module_paths[k],namespace+'.'+k,
        expected_manifest_sha256=expected_manifest_sha256) for k in order}
    plan=object.__new__(PreparedSourceBundle)
    fields=dict(verified=checked,module_paths=MappingProxyType(dict(module_paths)),
        module_plans=MappingProxyType(plans),namespace=namespace,
        external_modules=MappingProxyType(dict(external_modules)),
        packages=tuple(sorted(packages,key=lambda n:(n.count('.'),n))),order=tuple(order),
        dependencies=MappingProxyType({k:tuple(sorted(v)) for k,v in deps.items()}),
        aliases=tuple(aliases),deferred=tuple(deferred),import_event_limit=import_event_limit,
        **dict.fromkeys(bindings.FALSE_FLAGS,False))
    for key,value in fields.items():object.__setattr__(plan,key,value)
    state=_BundleAttempt(_key(plan),checked,plan.module_paths,plan.module_plans,plan.external_modules,checked.files,
        {k:sys.modules.get(k) for k in external_modules})
    object.__setattr__(plan,'_attempt',state)
    return plan


def execute_source_bundle(plan):
    _require(type(plan) is PreparedSourceBundle,'EXACT_SOURCE_BUNDLE_REQUIRED')
    raise ValueError('SOURCE_BUNDLE_RUNTIME_NOT_ADMITTED')


def _check_plan(plan):
    _require(type(plan) is PreparedSourceBundle and all(getattr(plan,f) is False for f in bindings.FALSE_FLAGS),
             'SOURCE_BUNDLE_CANNOT_GRANT_QUALIFICATION')
    a=plan._attempt
    _require(plan.verified is a.verified and plan.module_paths is a.paths and plan.module_plans is a.plans and plan.external_modules is a.externals
             and plan.verified.files is a.files and _key(plan)==a.key,'SOURCE_BUNDLE_PLAN_CHANGED')
    plan.verified.check()
    _require(all(sys.modules.get(k) is value for k,value in a.external_registry.items()),'EXTERNAL_MODULE_REGISTRY_CHANGED')


def _target(plan,kind,name):
    if kind=='external':return plan.external_modules[name]
    if name in plan._attempt.packages:return plan._attempt.packages[name]
    logical=name[len(plan.namespace)+1:]
    _require(logical in plan._attempt.bound,'BUNDLE_DEPENDENCY_NOT_LOADED')
    return plan._attempt.bound[logical].module


def _attribute(module,name):
    _require(name in vars(module),'MISSING_DECLARED_IMPORT_ATTRIBUTE')
    return vars(module)[name]


def _check_packages(plan):
    a=plan._attempt
    for name,package in a.packages.items():
        _require(sys.modules.get(name) is package,'BUNDLE_PACKAGE_REGISTRY_CHANGED')
        base=a.package_base[name];children={n.rpartition('.')[2]:sys.modules.get(n)
            for n in (*plan.packages,*(plan.namespace+'.'+k for k in plan.module_paths)) if n.rpartition('.')[0]==name}
        expected=dict(base,**children)
        _require(vars(package).keys()==expected.keys() and all(vars(package)[k] is v for k,v in expected.items())
                 and package.__path__==[] and package.__spec__.name==name
                 and package.__spec__.origin=='ch5-verified-namespace://'+name
                 and package.__spec__.loader is None,'BUNDLE_PACKAGE_BINDING_CHANGED')


@dataclass(frozen=True)
class BoundSourceBundle:
    plan: PreparedSourceBundle
    modules: object
    source_bindings: object
    packages: object
    receipt_json: bytes
    _alias_values: tuple
    runtime_admitted: bool=field(default=False,init=False)
    consumer_ready: bool=field(default=False,init=False)
    scientific_acceptance: bool=field(default=False,init=False)
    FORMAL_SOURCE_FREEZE: bool=field(default=False,init=False)
    formal_ha_accepted: bool=field(default=False,init=False)
    Results: bool=field(default=False,init=False)
    model_activation: bool=field(default=False,init=False)
    REAL_GE: bool=field(default=False,init=False)
    complete_module_dependency_closure: bool=field(default=False,init=False)

    @property
    def import_events(self):return tuple(self.plan._attempt.events)

    def bind_first_return_worker_session(self,session):
        """Attach this checked bundle to its own namespace's prepared session.

        Use the session class actually defined in this bundle, rather than the
        controller's separately loaded metadata class. All role/NumPy objects
        and the source declaration must match before attaching the callback.
        """
        self.check()
        by_path={path:name for name,path in self.plan.module_paths.items()}
        path='src/ch5_two_asset_hank/multi_province/outer_first_return_worker_session.py'
        _require(path in by_path,'BUNDLE_FIRST_RETURN_SESSION_SOURCE_MISSING')
        native=self.modules[by_path[path]]
        _require(type(session) is native.FirstReturnWorkerSession,'BUNDLE_ORIGINAL_SESSION_TYPE_REQUIRED')
        entry=session.worker_entry;roles=native.attempts.policy.executor.SOURCE_ROLES
        _require(entry.source_guard.declaration==self.plan.verified.declaration
            and entry.source_guard.root==self.plan.verified.root,'BUNDLE_SESSION_SOURCE_DECLARATION_CHANGED')
        _require(all(path in by_path and entry.roots['modules'].get(role) is self.modules[by_path[path]]
            for role,path in roles.items()) and set(entry.roots['modules'])==set(roles)
            and entry.roots['np'] is self.plan.external_modules.get('numpy'),
            'BUNDLE_SESSION_ORIGINAL_ROLE_OR_NUMPY_CHANGED')
        return native._bind_first_return_session_module_guard(session,self.check)

    def check(self):
        a=self.plan._attempt
        _require(a.status=='RETURNED','BUNDLE_TERMINAL_STOP:'+str(a.failure))
        try:
            _check_plan(self.plan);_check_packages(self.plan)
            _require(all(getattr(self,f) is False for f in bindings.FALSE_FLAGS),'BOUND_BUNDLE_CANNOT_GRANT_QUALIFICATION')
            _require(a.importer.__code__ is a.importer_code,'BUNDLE_IMPORTER_CODE_CHANGED')
            closure=dict(zip(a.importer.__code__.co_freevars,a.importer.__closure__ or ()))
            _require('callbacks' in closure and closure['callbacks'].cell_contents is a.observer_callbacks,
                     'BUNDLE_IMPORT_OBSERVER_CLOSURE_CHANGED')
            if a.observer_callbacks:
                _require(len(a.observer_callbacks)==len(a.observer_codes)==3
                         and all(getattr(method,'__self__',None) is a.import_observer
                         and getattr(getattr(method,'__func__',method),'__code__',None) is code
                         for method,code in zip(a.observer_callbacks,a.observer_codes)),
                         'BUNDLE_IMPORT_OBSERVER_BINDING_CHANGED')
            for logical,bound in self.source_bindings.items():
                _require(self.modules[logical] is bound.module,'BUNDLE_MODULE_VIEW_CHANGED');bound.check()
                table=a.builtins_maps[logical];expected=a.builtins_refs[logical]
                _require(bound.module.__dict__.get('__builtins__') is table and table.keys()==expected.keys()
                         and all(table[k] is v for k,v in expected.items()),'BUNDLE_BUILTINS_MAPPING_CHANGED')
            for row,original in self._alias_values:
                target=_target(self.plan,row['kind'],row['target'])
                expected=target if row['attribute'] is None else _attribute(target,row['attribute'])
                _require(expected is original and vars(self.modules[row['requester']]).get(row['bind']) is original,
                         'BUNDLE_IMPORT_ALIAS_CHANGED')
        except Exception as error:
            a.status='STOPPED'
            if a.failure is None:a.failure=type(error).__name__+':'+str(error)
            raise


def _execute_prepared_bundle(plan,*,_import_observer=None):
    """Dormant primitive, toy tests only; no fallback finder or global hook."""
    _require(type(plan) is PreparedSourceBundle,'EXACT_SOURCE_BUNDLE_REQUIRED')
    a=plan._attempt;_require(a.status=='PREPARED','SOURCE_BUNDLE_ATTEMPT_ALREADY_CONSUMED');a.status='ATTEMPTED'
    try:
        _check_plan(plan)
        names=('on_import_attempt','on_import_return','on_import_failure')
        _require(_import_observer is None or all(callable(getattr(_import_observer,n,None)) for n in names),
                 'EXPLICIT_IMPORT_OBSERVER_REQUIRED')
        a.import_observer=_import_observer
        callbacks=tuple(getattr(_import_observer,n) for n in names) if _import_observer is not None else ()
        a.observer_callbacks=callbacks
        a.observer_codes=tuple(getattr(getattr(method,'__func__',method),'__code__',None) for method in callbacks)
        _require(not any(n==plan.namespace or n.startswith(plan.namespace+'.') for n in tuple(sys.modules)),
                 'BUNDLE_NAMESPACE_ALREADY_EXISTS')
        for name in plan.packages:
            package=ModuleType(name);package.__package__=name;package.__path__=[]
            package.__spec__=importlib.util.spec_from_loader(name,loader=None,is_package=True,
                origin='ch5-verified-namespace://'+name)
            a.packages[name]=package;a.package_base[name]=dict(vars(package));sys.modules[name]=package
            parent,_,child=name.rpartition('.')
            if parent:vars(a.packages[parent])[child]=package
        full={plan.namespace+'.'+k:k for k in plan.module_paths}
        def explicit_import(name,globals=None,locals=None,fromlist=(),level=0):
            token=None
            try:
                _require(a.status in ('ATTEMPTED','RETURNED'),'BUNDLE_IMPORT_AFTER_TERMINAL_STOP')
                _require(type(name) is str and type(level) is int and level>=0
                         and type(globals) is dict,'EXPLICIT_IMPORT_CONTEXT_REQUIRED')
                requester=globals.get('__name__');logical=full.get(requester)
                _require(logical is not None and plan.module_plans[logical].partial_module is not None
                         and plan.module_plans[logical].partial_module.__dict__ is globals
                         and globals.get('__package__')==requester.rpartition('.')[0],'IMPORT_CONTEXT_CHANGED')
                _require(fromlist is None or type(fromlist) in (tuple,list),'EXPLICIT_IMPORT_FROM_LIST_REQUIRED')
                context=dict(requester=logical,name=name,level=level,fromlist=tuple(fromlist or ()))
                if callbacks:token=callbacks[0](context)
                _require(len(a.events)<plan.import_event_limit,'IMPORT_EVENT_LIMIT_EXCEEDED')
                kind,target=_resolve(plan.namespace,full,set(plan.packages),plan.external_modules,requester,name,level)
                module=_target(plan,kind,target)
                for item in fromlist or ():
                    _require(type(item) is str and item!='*','WILDCARD_IMPORT_UNSUPPORTED');_attribute(module,item)
                if not fromlist and level==0:
                    head=plan.namespace+'.'+name.split('.')[0] if kind=='internal' else name.split('.')[0]
                    module=_target(plan,kind,head)
                raw=bindings._canonical(dict(context,target=target,kind=kind))
                if callbacks:callbacks[1](token,raw)
                a.events.append(raw)
                return module
            except Exception as error:
                a.status='STOPPED'
                if a.failure is None:a.failure=type(error).__name__+':'+str(error)
                if callbacks:
                    try:callbacks[2](token,error)
                    except Exception as observer_error:
                        if a.observer_failure is None:a.observer_failure=type(observer_error).__name__+':'+str(observer_error)
                raise ImportError(str(error)) from error
        a.importer=explicit_import;a.importer_code=explicit_import.__code__
        for logical in plan.order:
            table=dict(vars(builtins),__import__=explicit_import)
            a.builtins_maps[logical]=table;a.builtins_refs[logical]=dict(table)
            bound=bindings._execute_prepared_module(plan.module_plans[logical],_initial_builtins=table)
            _require(a.status=='ATTEMPTED','BUNDLE_IMPORT_FAILURE_CAUGHT_BY_SOURCE')
            a.bound[logical]=bound
            parent,_,child=bound.plan.module_name.rpartition('.')
            vars(a.packages[parent])[child]=bound.module
        aliases=[]
        for row in plan.aliases:
            target=_target(plan,row['kind'],row['target'])
            value=target if row['attribute'] is None else _attribute(target,row['attribute'])
            _require(vars(a.bound[row['requester']].module).get(row['bind']) is value,'INITIAL_BUNDLE_ALIAS_MISMATCH')
            aliases.append((row,value))
        receipt=bindings._canonical(dict(scope='DORMANT_EXPLICIT_DAG_BUNDLE_NOT_RUNTIME_ADMISSION',
            manifest_sha256=plan.verified.declaration_sha256,order=plan.order,
            initial_alias_links_checked=len(aliases),deferred_imports=plan.deferred,
            uncovered_external_modules=sorted(plan.external_modules),initial_import_event_count=len(a.events),
            synthetic_packages_only=True,eager_dependencies_only_for_order=True,
            deferred_targets_must_already_be_loaded=True,import_event_limit=plan.import_event_limit,
            bundle_declaration_sha256=bindings._sha(a.key),**dict.fromkeys(bindings.FALSE_FLAGS,False)))
        result=BoundSourceBundle(plan,MappingProxyType({k:v.module for k,v in a.bound.items()}),
            MappingProxyType(dict(a.bound)),MappingProxyType(dict(a.packages)),receipt,tuple(aliases))
        a.status='RETURNED';result.check();return result
    except Exception as error:
        a.status='STOPPED'
        if a.failure is None:a.failure=type(error).__name__+':'+str(error)
        raise
