"""Native Windows process containment for Node observations (no shell wrappers).

Create suspended, assign to a non-breakaway kill-on-close Job, then resume.
A failed containment/policy step never executes the test outside the Job.
"""
import ctypes
from contextlib import contextmanager
from ctypes import wintypes
import os
import math
from pathlib import Path
import shutil
import subprocess
import time
import tempfile

from bootstrap import sha256


class WindowsJob:
    def __init__(self):
        if os.name != 'nt':
            raise OSError('WindowsJob requires native Windows')
        import _winapi
        self.api = _winapi
        self.kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        signatures = {
            'CreateJobObjectW': ([ctypes.c_void_p, wintypes.LPCWSTR], wintypes.HANDLE),
            'SetInformationJobObject': ([wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD], wintypes.BOOL),
            'AssignProcessToJobObject': ([wintypes.HANDLE, wintypes.HANDLE], wintypes.BOOL),
            'TerminateJobObject': ([wintypes.HANDLE, wintypes.UINT], wintypes.BOOL),
            'OpenProcess': ([wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE),
            'ResumeThread': ([wintypes.HANDLE], wintypes.DWORD),
            'QueryInformationJobObject': ([wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p], wintypes.BOOL),
        }
        for name, (args, result) in signatures.items():
            function = getattr(self.kernel, name)
            function.argtypes, function.restype = args, result

        class BasicLimits(ctypes.Structure):
            _fields_ = [('PerProcessUserTimeLimit', ctypes.c_int64), ('PerJobUserTimeLimit', ctypes.c_int64),
                        ('LimitFlags', wintypes.DWORD), ('MinimumWorkingSetSize', ctypes.c_size_t),
                        ('MaximumWorkingSetSize', ctypes.c_size_t), ('ActiveProcessLimit', wintypes.DWORD),
                        ('Affinity', ctypes.c_size_t), ('PriorityClass', wintypes.DWORD),
                        ('SchedulingClass', wintypes.DWORD)]

        class IO(ctypes.Structure):
            _fields_ = [(name, ctypes.c_uint64) for name in
                        ('ReadOperationCount', 'WriteOperationCount', 'OtherOperationCount',
                         'ReadTransferCount', 'WriteTransferCount', 'OtherTransferCount')]

        class Limits(ctypes.Structure):
            _fields_ = [('BasicLimitInformation', BasicLimits), ('IoInfo', IO),
                        ('ProcessMemoryLimit', ctypes.c_size_t), ('JobMemoryLimit', ctypes.c_size_t),
                        ('PeakProcessMemoryUsed', ctypes.c_size_t), ('PeakJobMemoryUsed', ctypes.c_size_t)]

        self.handle = self.kernel.CreateJobObjectW(None, None)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        limits = Limits()
        limits.BasicLimitInformation.LimitFlags = 0x2000  # KILL_ON_JOB_CLOSE; no breakaway flags.
        if not self.kernel.SetInformationJobObject(self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            error = ctypes.WinError(ctypes.get_last_error())
            self.api.CloseHandle(self.handle)
            raise error
        self.process = None
        self.pid = None
        self.cleanup = None
        self.exit_code = None

    def start(self, argv, env, cwd, stdout, stderr):
        import msvcrt
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESTDHANDLES
        with open(os.devnull, 'rb') as stdin:
            handles = [msvcrt.get_osfhandle(file.fileno()) for file in (stdin, stdout, stderr)]
            previous = [os.get_handle_inheritable(handle) for handle in handles]
            try:
                for handle in handles:
                    os.set_handle_inheritable(handle, True)
                startup.hStdInput, startup.hStdOutput, startup.hStdError = handles
                startup.lpAttributeList = {'handle_list': handles}
                process, thread, pid, _ = self.api.CreateProcess(
                    str(argv[0]), subprocess.list2cmdline(list(map(str, argv))), None, None,
                    True, 0x4 | 0x400, env, str(cwd), startup)  # SUSPENDED | UNICODE_ENVIRONMENT
            finally:
                for handle, inherit in zip(handles, previous):
                    os.set_handle_inheritable(handle, inherit)
        self.process, self.pid = process, pid
        try:
            if not self.kernel.AssignProcessToJobObject(self.handle, process):
                raise ctypes.WinError(ctypes.get_last_error())
            if self.kernel.ResumeThread(thread) == 0xffffffff:
                raise ctypes.WinError(ctypes.get_last_error())
        except BaseException:
            self.api.TerminateProcess(process, 1)
            self.api.WaitForSingleObject(process, 5000)
            raise
        finally:
            self.api.CloseHandle(thread)

    def wait(self, timeout):
        result = self.api.WaitForSingleObject(self.process, max(1, int(timeout * 1000)))
        if result == 258:
            raise subprocess.TimeoutExpired('Windows Job process', timeout)
        if result != 0:
            raise OSError('Unexpected Windows process wait result: ' + str(result))
        return self.api.GetExitCodeProcess(self.process)

    def close(self):
        if not self.handle:
            return
        member_handles = []
        try:
            # Hold synchronization handles before killing; ActiveProcesses alone
            # can reach zero before terminated descendants release file handles.
            buffer = ctypes.create_string_buffer(8 + 4096 * ctypes.sizeof(ctypes.c_size_t))
            if not self.kernel.QueryInformationJobObject(self.handle, 3, buffer, ctypes.sizeof(buffer), None):
                raise ctypes.WinError(ctypes.get_last_error())
            count = ctypes.c_uint32.from_buffer(buffer, 4).value
            for index in range(count):
                pid = ctypes.c_size_t.from_buffer(buffer, 8 + index * ctypes.sizeof(ctypes.c_size_t)).value
                handle = self.kernel.OpenProcess(0x100000, False, pid)
                if handle:
                    member_handles.append(handle)
            if not self.kernel.TerminateJobObject(self.handle, 1):
                raise ctypes.WinError(ctypes.get_last_error())
            for handle in member_handles:
                if self.api.WaitForSingleObject(handle, 5000) != 0:
                    raise OSError('Windows Job member did not terminate')
            # Query accounting until every descendant is gone, not merely root exit.
            class Accounting(ctypes.Structure):
                _fields_ = [(name, ctypes.c_int64) for name in
                            ('TotalUserTime', 'TotalKernelTime', 'ThisPeriodTotalUserTime', 'ThisPeriodTotalKernelTime')] + [
                            (name, wintypes.DWORD) for name in
                            ('TotalPageFaultCount', 'TotalProcesses', 'ActiveProcesses', 'TotalTerminatedProcesses')]
            deadline = time.monotonic() + 5
            while True:
                accounting = Accounting()
                if not self.kernel.QueryInformationJobObject(self.handle, 1, ctypes.byref(accounting), ctypes.sizeof(accounting), None):
                    raise ctypes.WinError(ctypes.get_last_error())
                if accounting.ActiveProcesses == 0:
                    self.cleanup = dict(method='windows-job', active_processes=0, tree_terminated=True,
                                        total_processes=accounting.TotalProcesses,
                                        terminated_processes=accounting.TotalTerminatedProcesses)
                    if self.process is not None:
                        self.exit_code = self.api.GetExitCodeProcess(self.process)
                    break
                if time.monotonic() >= deadline:
                    raise OSError('Windows Job still has active descendants after termination')
                time.sleep(.01)
        finally:
            for handle in member_handles:
                self.api.CloseHandle(handle)
            self.api.CloseHandle(self.handle)
            self.handle = None
            if self.process is not None:
                self.api.CloseHandle(self.process)
                self.process = None


def execute(argv, env, cwd, timeout, output):
    if not math.isfinite(timeout) or not 0 < timeout <= 0xfffffffe / 1000:
        raise ValueError('Windows timeout must fit a finite DWORD millisecond budget')
    started = time.monotonic()
    code, reason, job, winerror = None, None, None, None
    status = 'blocked-launch'
    paths = [Path(output) / (stream + '.log') for stream in ('stdout', 'stderr')]
    with paths[0].open('wb') as stdout, paths[1].open('wb') as stderr:
        try:
            job = WindowsJob()
            job.start(argv, env, cwd, stdout, stderr)
            try:
                code = job.wait(timeout)
                # Win32 exception NTSTATUS values are not POSIX signals.
                status = 'crash' if code >= 0x80000000 else 'fail' if code else 'exit-zero'
            except subprocess.TimeoutExpired:
                status, reason = 'timeout', 'Process exceeded the observation budget'
        except OSError as error:
            status, reason, winerror = 'blocked-launch', str(error), getattr(error, 'winerror', None)
        finally:
            if job is not None:
                job.close()
                if status == 'timeout':
                    code = job.exit_code
    return dict(status=status, reason=reason, winerror=winerror, returncode=code, exit_code=code, signal=None,
                seconds=round(time.monotonic() - started, 3),
                cleanup=job.cleanup if job else None,
                logs={p.stem: dict(path=str(p), bytes=p.stat().st_size, sha256=sha256(p)) for p in paths})


def child_node_path(directory, command):
    """Use real executable bytes for CreateProcess PATH lookup, never a .cmd.

    Copying a Linux-built APE to node.exe does NOT prove its arg0 dispatch. The
    runner measures both child modes and records unsupported dispatch explicitly.
    """
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / 'node.exe'
    shutil.copy2(command[0], target)
    return dict(directory=str(directory), command=list(map(str, command)),
                executable_sha256=sha256(target), method='exact-byte-node.exe',
                supported=None)


@contextmanager
def private_directory(prefix='dOne parity ', parent=None):
    """Native private directory with bounded Windows file-release retries.

    Job containment has already confirmed zero members before this cleanup.
    Windows can briefly retain directory/file references after process signaling.
    Exhaustion is an error; neither leaked trees nor failed cleanup are ignored.
    """
    path = Path(tempfile.mkdtemp(prefix=prefix, dir=parent))
    try:
        yield str(path)
    finally:
        deadline = time.monotonic() + 5
        while path.exists():
            try:
                shutil.rmtree(extended_path(path) if os.name == 'nt' else path)
            except PermissionError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(.05)


def extended_path(path):
    """Use extended syntax for archive/tree filesystem I/O, not process cwd."""
    path = str(Path(path).absolute())
    if path.startswith('\\\\?\\'):
        return Path(path)
    if path.startswith('\\\\'):
        return Path('\\\\?\\UNC\\' + path[2:])
    return Path('\\\\?\\' + path)
