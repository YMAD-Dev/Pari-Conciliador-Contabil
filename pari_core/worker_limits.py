"""Limite de memória só no worker contábil; nunca altera o processo da interface."""
import os

_job_handle=None


def bound_accounting_worker():
    global _job_handle
    if os.name!='nt':
        import resource
        resource.setrlimit(resource.RLIMIT_AS,(1024**3,1024**3))
        return
    import ctypes as c
    from ctypes import wintypes as w
    class Basic(c.Structure):
        _fields_=[('process_time',c.c_int64),('job_time',c.c_int64),('flags',w.DWORD),
            ('min_working_set',c.c_size_t),('max_working_set',c.c_size_t),('processes',w.DWORD),
            ('affinity',c.c_size_t),('priority',w.DWORD),('scheduling',w.DWORD)]
    class Counters(c.Structure):
        _fields_=[(name,c.c_uint64) for name in ['read_ops','write_ops','other_ops','read_bytes','write_bytes','other_bytes']]
    class Extended(c.Structure):
        _fields_=[('basic',Basic),('io',Counters),('process_memory',c.c_size_t),('job_memory',c.c_size_t),
            ('peak_process_memory',c.c_size_t),('peak_job_memory',c.c_size_t)]
    kernel=c.WinDLL('kernel32',use_last_error=True)
    kernel.CreateJobObjectW.argtypes=[c.c_void_p,w.LPCWSTR];kernel.CreateJobObjectW.restype=w.HANDLE
    kernel.SetInformationJobObject.argtypes=[w.HANDLE,c.c_int,c.c_void_p,w.DWORD];kernel.SetInformationJobObject.restype=w.BOOL
    kernel.AssignProcessToJobObject.argtypes=[w.HANDLE,w.HANDLE];kernel.AssignProcessToJobObject.restype=w.BOOL
    kernel.GetCurrentProcess.restype=w.HANDLE
    kernel.CloseHandle.argtypes=[w.HANDLE]
    handle=kernel.CreateJobObjectW(None,None)
    if not handle:raise OSError('WORKER_ISOLATION_REQUIRED')
    limit=Extended();limit.basic.flags=0x100|0x200|0x2000
    limit.process_memory=512*1024*1024;limit.job_memory=1024**3
    if not kernel.SetInformationJobObject(handle,9,c.byref(limit),c.sizeof(limit)) or not kernel.AssignProcessToJobObject(handle,kernel.GetCurrentProcess()):
        kernel.CloseHandle(handle);raise OSError('WORKER_ISOLATION_REQUIRED')
    _job_handle=handle
