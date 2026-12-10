"""Add private channel servicing to the existing one-worker Job lifecycle.

The original Job/deadline/cleanup driver stays unchanged. Pipe IO runs on a
separate bounded-lifetime thread, never inside the supervising wait loop.
Public execution refuses; private tests supply fake native backends and pipes.
"""
import ctypes
import json
from threading import Thread
import time


def _need(ok, reason):
    if not ok:raise ValueError(reason)


class _KernelWithPrivateCreation:
    def __init__(self, kernel, pipes, startup_type):
        self.original,self.pipes,self.startup_type=kernel,pipes,startup_type
    def __getattr__(self,name):return getattr(self.original,name)
    def CreateProcessW(self,*args):
        self.pipes.create()
        return self.pipes.create_process(self.original.CreateProcessW,args,self.startup_type)


class ChannelLifecycleBackend:
    """Delegate hard protection to the original backend; own only new pipe IO."""
    def __init__(self, base, *, pipe_module, service, max_frame_bytes, max_wire_bytes, thread_factory=Thread):
        _need(base.plan.status=='PREPARED' and callable(service) and callable(thread_factory)
              and type(max_frame_bytes) is int and 0<max_frame_bytes<=4*1024*1024
              and type(max_wire_bytes) is int and max_wire_bytes>0,
              'EXPLICIT_UNUSED_CHANNEL_LIFECYCLE_REQUIRED')
        _need(getattr(base.plan._attempt,'_private_channel_owner',None) is None,'CHANNEL_LIFECYCLE_ALREADY_BOUND')
        self.base,self.pipe_module,self.service=base,pipe_module,service
        self.cap,self.thread_factory=max_frame_bytes,thread_factory
        self.wire_cap,self.endpoint=max_wire_bytes,None
        self.pipes=self.thread=None
        self.server_failure=self.server_result=None
        self.server_done=False;self.closed=False
        base.plan._attempt._private_channel_owner=self

    def __getattr__(self,name):return getattr(self.base,name)

    def create_job(self,resources):
        # This original call verifies the consumed finite decision before the
        # kernel is loaded or either a Job or a pipe is acquired.
        self.base.create_job(resources)
        kernel=self.base._state.kernel
        _need(kernel is not None,'ORIGINAL_LAZY_KERNEL_REQUIRED')
        self.pipes=self.pipe_module.PrivateChildPipes(kernel)
        self.base._state.kernel=_KernelWithPrivateCreation(kernel,self.pipes,self.base_native_startup_type())

    def base_native_startup_type(self):
        # The pinned backend's own module, not a second ABI/launcher definition.
        function=getattr(self.base.create_suspended,'__func__',None)
        _need(function is not None and 'native' in function.__globals__,'ORIGINAL_NATIVE_BACKEND_REQUIRED')
        return function.__globals__['native']._Startup

    def create_suspended(self,resources,declaration_sha256):
        self.base.create_suspended(resources,declaration_sha256)
        _need(self.pipes is not None,'CREATED_PRIVATE_PIPES_REQUIRED')
        self.pipes.close_child_ends()
        _need(not self.pipes.errors,'PRIVATE_CHILD_END_CLOSE_FAILED')

    def verify_peer(self,hello):
        r=self.base.plan._attempt.resources
        observed=self.base.read_process(r.process_handle)
        job=self.base.read_job(r.job_handle,r.process_handle)
        limit=self.base.plan.counter._limits['process_commit_bytes']
        flags=self.base.plan._attempt.binding
        _need(observed.process_id==r.process_id==hello['pid'] and type(hello['pid']) is int
              and observed.creation_time_100ns==r.creation_time_100ns==hello['creation_time_100ns']
              and observed.exit_time_100ns==0 and job.member is True and job.limit_flags==0x2108
              and job.active_process_limit==job.total_processes==job.active_processes==1
              and job.terminated_processes==0 and job.process_memory_limit==limit
              and observed.current_commit_bytes<=observed.peak_commit_bytes<=limit
              and flags is not None,'CURRENT_OWNED_JOB_PEER_CHANGED')
        # The same original binding checks current handle, creation time and Job.
        flags()

    def resume_thread(self,thread):
        _need(self.thread is None and self.pipes is not None,'ONE_PRIVATE_CHANNEL_SERVICE_REQUIRED')
        plan=self.base.plan;resources=plan._attempt.resources
        deadline=plan._attempt.started_ns+plan.counter._limits['wall_clock_seconds']*1_000_000_000
        endpoint=self.pipes.endpoint(deadline_ns=deadline,max_frame_bytes=self.cap,max_wire_bytes=self.wire_cap)
        self.endpoint=endpoint
        def serve():
            try:
                self.server_result=self.service(endpoint,resources)
                _need(type(self.server_result) is dict and self.server_result.get('runtime_admitted') is False
                      and self.server_result.get('scientific_acceptance') is False,'UNQUALIFIED_PARENT_RESULT_REQUIRED')
            except BaseException as error:
                self.server_failure=type(error).__name__+':'+str(error)
            finally:self.server_done=True
        self.thread=self.thread_factory(target=serve,name='CH5-private-parent-channel',daemon=True)
        self.thread.start()
        return self.base.resume_thread(thread)

    def wait_process(self,process,timeout_ms):
        # Cleanup waits must retain the original independent cleanup allowance.
        if self.thread is None or self.base.plan.counter._status!='OPEN' or timeout_ms==0:
            return self.base.wait_process(process,timeout_ms)
        _need(type(timeout_ms) is int and timeout_ms>=0,'FINITE_PRIVATE_CHANNEL_WAIT_REQUIRED')
        a=self.base.plan._attempt
        deadline=min(self.base.now_ns()+timeout_ms*1_000_000,
                     a.started_ns+self.base.plan.counter._limits['wall_clock_seconds']*1_000_000_000)
        exited=False
        while True:
            if self.server_failure is not None:raise RuntimeError('PARENT_CHANNEL_STOP:'+self.server_failure)
            now=self.base.now_ns()
            if now>=deadline:return 'TIMEOUT'
            if not exited:
                state=self.base.wait_process(process,min(25,max(0,(deadline-now)//1_000_000)))
                _need(state in ('EXITED','TIMEOUT'),'PRIVATE_CHANNEL_WAIT_STATE_UNKNOWN')
                exited=state=='EXITED'
            if exited and self.server_done:return 'EXITED'
            if exited:self.thread.join(min(.025,max(0,(deadline-self.base.now_ns())/1_000_000_000)))

    def finish_channel(self):
        _need(not self.closed,'PRIVATE_CHANNEL_CLEANUP_SINGLE_USE')
        self.closed=True
        if self.thread is not None:
            self.thread.join(self.base.plan.cleanup_wait_ms/1000)
            if self.thread.is_alive():return False
        return self.pipes is None or self.pipes.close()

    def snapshot(self):
        return dict(server_done=self.server_done,server_failure=self.server_failure,
            owned_pipe_roles=[] if self.pipes is None else sorted(self.pipes.handles),
            pipe_cleanup_errors=[] if self.pipes is None else list(self.pipes.errors),
            thread_alive=self.thread is not None and self.thread.is_alive(),
            control_wire=None if self.endpoint is None else self.endpoint.snapshot(),
            runtime_admitted=False,scientific_acceptance=False,actual_OS_backend_qualified=False,
            cross_process_qualified=False,NEW_RUN_BUDGET=0)


def execute_parent_worker_channel(backend):
    raise ValueError('PARENT_WORKER_CHANNEL_RUNTIME_NOT_ADMITTED')


def _execute_parent_worker_channel(backend, *, lifecycle, output_budget=None):
    """Private integrated seam. No default OS or scientific backend is selected."""
    _need(type(backend) is ChannelLifecycleBackend,'EXACT_CHANNEL_LIFECYCLE_REQUIRED')
    result=None;failure=None;cleanup=False;cleanup_failure=None;log_failure=None
    try:
        result=lifecycle._execute_worker_lifecycle(backend.base.plan,_backend=backend,output_budget=output_budget)
    except BaseException as error:
        failure=type(error).__name__+':'+str(error)
    finally:
        try:cleanup=backend.finish_channel()
        except BaseException as error:cleanup_failure=type(error).__name__+':'+str(error)
        if output_budget is not None:
            # Existing supervisor_log partition, no extra output/ledger file.
            try:
                output_budget.event('supervisor_log',dict(event='PRIVATE_CHANNEL_FINAL',cleanup_verified=cleanup,
                    server_failure=backend.server_failure,controller_failure=failure,cleanup_failure=cleanup_failure))
            except BaseException as error:log_failure=type(error).__name__+':'+str(error)
    receipt=None if result is None else json.loads(result.receipt_json)
    complete=(result is not None and failure is cleanup_failure is log_failure is None
              and result.cleanup_verified and cleanup and backend.server_done and backend.server_failure is None
              and result.outcome=='EXIT_REPORTED_UNVALIDATED')
    return dict(status='RETURNED_UNACCEPTED' if complete else 'STOPPED',lifecycle=receipt,
        channel=backend.snapshot(),result=backend.server_result,pipe_cleanup_verified=cleanup,
        failure=failure,cleanup_failure=cleanup_failure,log_failure=log_failure,
        runtime_admitted=False,scientific_acceptance=False,Results=False,REAL_GE=False,NEW_RUN_BUDGET=0)
