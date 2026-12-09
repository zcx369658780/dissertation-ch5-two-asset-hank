"""Private inherited pipes and bounded framing; lazy/injected Win32 only.

No named listener, key file, shell, default kernel or run grant. The supervising
thread must remain outside blocking pipe writes and kill the Job at deadline.
Tests inject API substitutes; implementation is not live OS qualification.
"""
import ctypes
from ctypes import wintypes as w
import struct
import json
import time


def _need(ok, reason):
    if not ok:
        raise ValueError(reason)


class _Security(ctypes.Structure):
    _fields_ = [('nLength', w.DWORD), ('lpSecurityDescriptor', ctypes.c_void_p), ('bInheritHandle', w.BOOL)]


def _configure(kernel):
    signatures = {
        'CreatePipe': ([ctypes.POINTER(w.HANDLE), ctypes.POINTER(w.HANDLE), ctypes.POINTER(_Security), w.DWORD], w.BOOL),
        'SetHandleInformation': ([w.HANDLE, w.DWORD, w.DWORD], w.BOOL),
        'InitializeProcThreadAttributeList': ([ctypes.c_void_p, w.DWORD, w.DWORD, ctypes.POINTER(ctypes.c_size_t)], w.BOOL),
        'UpdateProcThreadAttribute': ([ctypes.c_void_p, w.DWORD, ctypes.c_size_t, ctypes.c_void_p,
                                      ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p], w.BOOL),
        'DeleteProcThreadAttributeList': ([ctypes.c_void_p], None),
        'ReadFile': ([w.HANDLE, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD), ctypes.c_void_p], w.BOOL),
        'WriteFile': ([w.HANDLE, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD), ctypes.c_void_p], w.BOOL),
        'PeekNamedPipe': ([w.HANDLE, ctypes.c_void_p, w.DWORD, ctypes.c_void_p, ctypes.POINTER(w.DWORD), ctypes.c_void_p], w.BOOL),
        'GetStdHandle': ([w.DWORD], w.HANDLE), 'GetFileType': ([w.HANDLE], w.DWORD),
        'CloseHandle': ([w.HANDLE], w.BOOL)}
    for name, (args, result) in signatures.items():
        fn = getattr(kernel, name); fn.argtypes = args; fn.restype = result


def _ok(value):
    if not value:
        raise OSError('PRIVATE_PIPE_API_FAILED')


class FramedPipe:
    def __init__(self, read_some, write_some, *, max_frame_bytes, max_wire_bytes, deadline_ns, clock_ns):
        _need(all(callable(fn) for fn in (read_some, write_some, clock_ns)) and type(max_frame_bytes) is int
              and 0 < max_frame_bytes <= 4 * 1024 * 1024 and type(max_wire_bytes) is int and max_wire_bytes>0
              and type(deadline_ns) is int and deadline_ns > 0,
              'EXPLICIT_BOUNDED_PIPE_REQUIRED')
        self._read, self._write = read_some, write_some
        self._clock, self._deadline, self._cap = clock_ns, deadline_ns, max_frame_bytes
        self.status, self.failure = 'OPEN', None
        self._last = None
        self.sent = self.received = 0
        self.wire_limit,self.wire_reserved,self.wire_returned=max_wire_bytes,0,0

    def _reserve(self,n):
        _need(self.wire_reserved+n<=self.wire_limit,'PRIVATE_PIPE_SHARED_BYTE_HEADROOM_EXCEEDED')
        self.wire_reserved+=n

    def _tick(self):
        _need(self.status == 'OPEN', 'PIPE_ALREADY_STOPPED')
        now = self._clock()
        _need(type(now) is int and 0 <= now < self._deadline
              and (self._last is None or now >= self._last), 'PRIVATE_PIPE_DEADLINE')
        self._last = now

    def _exact(self, n):
        result = bytearray()
        while len(result) < n:
            self._tick()
            raw = self._read(n - len(result), self._deadline)
            _need(type(raw) is bytes and 0 < len(raw) <= n - len(result), 'PIPE_EOF_OR_INVALID_READ')
            result.extend(raw)
            self.wire_returned+=len(raw)
        return bytes(result)

    def send(self, raw):
        try:
            self._tick()
            _need(type(raw) is bytes and 0 < len(raw) <= self._cap, 'PIPE_FRAME_CAP_EXCEEDED')
            frame = struct.pack('!I', len(raw)) + raw
            self._reserve(len(frame))
            offset = 0
            while offset < len(frame):
                self._tick()
                part = frame[offset:offset + 4096]
                n = self._write(part, self._deadline)
                _need(type(n) is int and 0 < n <= len(part), 'PIPE_INVALID_WRITE_RETURN')
                offset += n
                self.wire_returned+=n
            self._tick(); self.sent += 1
        except BaseException as error:
            self.status, self.failure = 'STOPPED', type(error).__name__ + ':' + str(error)
            raise

    def receive(self):
        try:
            self._reserve(4)
            size = struct.unpack('!I', self._exact(4))[0]
            _need(0 < size <= self._cap, 'PIPE_FRAME_CAP_EXCEEDED')
            self._reserve(size)
            raw = self._exact(size)
            self._tick(); self.received += 1
            return raw
        except BaseException as error:
            self.status, self.failure = 'STOPPED', type(error).__name__ + ':' + str(error)
            raise

    def snapshot(self):
        return dict(wire_limit=self.wire_limit,wire_reserved=self.wire_reserved,wire_returned=self.wire_returned,
                    sent=self.sent,received=self.received,status=self.status,failure=self.failure)


def output_channel_headroom(allocation_raw):
    """Control IO uses only existing unallocated global file-IO capacity.

    Each byte sent is read once, so combined send+receive at either endpoint
    bounds total control bytes globally for both read and write categories.
    """
    d=json.loads(allocation_raw);caps=d['global_caps'];roles=d['roles']
    written=sum(r['write_cap'] for r in roles.values())
    read=sum(sum(r['read_caps'].values()) for r in roles.values())
    room=min(caps['output_bytes_written']-written,caps['output_bytes_read']-read)
    _need(type(room) is int and room>0,'NO_EXISTING_CONTROL_BYTE_HEADROOM')
    return room


def _endpoint(kernel, read_handle, write_handle, *, deadline_ns, max_frame_bytes, max_wire_bytes, clock_ns=time.monotonic_ns):
    _need(read_handle != write_handle and all(kernel.GetFileType(h) == 3 for h in (read_handle, write_handle)),
          'DISTINCT_PRIVATE_PIPE_HANDLES_REQUIRED')
    def read(n, deadline):
        while True:
            _need(clock_ns() < deadline, 'PRIVATE_PIPE_DEADLINE')
            available = w.DWORD()
            _ok(kernel.PeekNamedPipe(read_handle, None, 0, None, ctypes.byref(available), None))
            if available.value:
                size = min(n, available.value); buffer = ctypes.create_string_buffer(size); returned = w.DWORD()
                _ok(kernel.ReadFile(read_handle, buffer, size, ctypes.byref(returned), None))
                _need(0 < returned.value <= size, 'PIPE_EOF_OR_INVALID_READ')
                return buffer.raw[:returned.value]
            time.sleep(.005)
    def write(raw, deadline):
        _need(clock_ns() < deadline, 'PRIVATE_PIPE_DEADLINE')
        returned = w.DWORD(); buffer = ctypes.create_string_buffer(raw)
        _ok(kernel.WriteFile(write_handle, buffer, len(raw), ctypes.byref(returned), None))
        return int(returned.value)
    return FramedPipe(read, write, max_frame_bytes=max_frame_bytes,max_wire_bytes=max_wire_bytes,
                      deadline_ns=deadline_ns, clock_ns=clock_ns)


class PrivateChildPipes:
    def __init__(self, kernel):
        _configure(kernel)
        self.kernel, self.handles, self.errors = kernel, {}, []
        self.created = False
        self.process_attempted = False

    def create(self):
        _need(not self.created, 'PRIVATE_PIPES_SINGLE_USE')
        self.created = True
        security = _Security(ctypes.sizeof(_Security), None, True)
        try:
            for read_role, write_role in (('child_read', 'parent_write'), ('parent_read', 'child_write')):
                read, write = w.HANDLE(), w.HANDLE()
                _ok(self.kernel.CreatePipe(ctypes.byref(read), ctypes.byref(write), ctypes.byref(security), 65536))
                self.handles[read_role], self.handles[write_role] = int(read.value), int(write.value)
                _need(len(set(self.handles.values())) == len(self.handles), 'DUPLICATE_PRIVATE_PIPE_HANDLE')
            for role in ('parent_read', 'parent_write'):
                _ok(self.kernel.SetHandleInformation(self.handles[role], 1, 0))
        except BaseException:
            self.close()
            raise

    def create_process(self, original, args, startup_type):
        """Intercept only CreateProcessW; keep the original command/PI ownership.

        No post-success exception may hide process handles from the lifecycle.
        Child ends are closed by the wrapper after it registers the real PI.
        """
        _need(self.created and not self.process_attempted
              and set(self.handles) == {'child_read','child_write','parent_read','parent_write'},
              'UNUSED_PRIVATE_PIPE_PAIR_REQUIRED')
        self.process_attempted = True
        class Extended(ctypes.Structure):
            _fields_ = [('StartupInfo', startup_type), ('lpAttributeList', ctypes.c_void_p)]
        size = ctypes.c_size_t()
        self.kernel.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(size))
        _need(0 < size.value <= 1024 * 1024, 'BOUNDED_STARTUP_ATTRIBUTE_LIST_REQUIRED')
        storage = ctypes.create_string_buffer(size.value)
        _ok(self.kernel.InitializeProcThreadAttributeList(storage, 1, 0, ctypes.byref(size)))
        process_error = None
        try:
            handles = (w.HANDLE * 2)(self.handles['child_read'], self.handles['child_write'])
            _ok(self.kernel.UpdateProcThreadAttribute(storage, 0, 0x20002, handles, ctypes.sizeof(handles), None, None))
            startup = Extended(); startup.StartupInfo = args[8]._obj
            startup.StartupInfo.cb = ctypes.sizeof(Extended)
            startup.StartupInfo.dwFlags |= 0x100
            startup.StartupInfo.hStdInput = self.handles['child_read']
            startup.StartupInfo.hStdOutput = self.handles['child_write']
            startup.StartupInfo.hStdError = None
            startup.lpAttributeList = ctypes.cast(storage, ctypes.c_void_p).value
            call = list(args); call[4] = True; call[5] |= 0x80000
            call[8] = ctypes.cast(ctypes.byref(startup), ctypes.POINTER(startup_type))
            result = original(*call)
            if not result: process_error = ctypes.get_last_error()
            return result
        finally:
            try:
                self.kernel.DeleteProcThreadAttributeList(storage)
            except BaseException as error:
                self.errors.append('ATTRIBUTE_CLEANUP:' + type(error).__name__ + ':' + str(error))
            if process_error is not None: ctypes.set_last_error(process_error)

    def close_child_ends(self):
        self._close_roles(('child_read','child_write'))

    def _close_roles(self, roles):
        for role in roles:
            if role in self.handles:
                try:
                    _ok(self.kernel.CloseHandle(self.handles[role])); del self.handles[role]
                except BaseException as error:
                    self.errors.append(role + ':' + type(error).__name__ + ':' + str(error))

    def close(self):
        self._close_roles(tuple(self.handles))
        return not self.handles and not self.errors

    def endpoint(self, *, deadline_ns, max_frame_bytes, max_wire_bytes):
        _need(set(self.handles) == {'parent_read','parent_write'} and not self.errors,
              'ONLY_PARENT_PRIVATE_PIPE_ENDS_REQUIRED')
        return _endpoint(self.kernel, self.handles['parent_read'], self.handles['parent_write'],
                         deadline_ns=deadline_ns, max_frame_bytes=max_frame_bytes,max_wire_bytes=max_wire_bytes)


def _inherited_child_endpoint(kernel, *, deadline_ns, max_frame_bytes, max_wire_bytes):
    _configure(kernel)
    read = kernel.GetStdHandle(-10 & 0xFFFFFFFF)
    write = kernel.GetStdHandle(-11 & 0xFFFFFFFF)
    _need(read and write and read not in (-1, 0xFFFFFFFFFFFFFFFF) and write not in (-1, 0xFFFFFFFFFFFFFFFF),
          'INHERITED_PRIVATE_PIPE_HANDLES_REQUIRED')
    return _endpoint(kernel, int(read), int(write), deadline_ns=deadline_ns, max_frame_bytes=max_frame_bytes,
                     max_wire_bytes=max_wire_bytes)
