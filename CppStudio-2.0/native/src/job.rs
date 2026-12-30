use pyo3::prelude::*;
use std::io;
use std::os::windows::io::{AsRawHandle, FromRawHandle, OwnedHandle};
use windows_sys::Win32::Foundation::{GetLastError, ERROR_ALREADY_EXISTS};
use windows_sys::Win32::System::JobObjects::{
    CreateJobObjectW, JobObjectExtendedLimitInformation, SetInformationJobObject,
    TerminateJobObject, JOBOBJECT_EXTENDED_LIMIT_INFORMATION, JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
};

/// Only the editor retains this handle after the runner joins.
/// Dropping it also covers an unexpected editor exit.
#[pyclass]
pub(crate) struct ProcessJob {
    handle: OwnedHandle,
}

#[pymethods]
impl ProcessJob {
    #[new]
    fn new(name: &str) -> PyResult<Self> {
        let wide: Vec<u16> = name.encode_utf16().chain([0]).collect();
        // SAFETY: wide is terminated and lives through the call. No inheritance.
        let raw = unsafe { CreateJobObjectW(std::ptr::null(), wide.as_ptr()) };
        if raw.is_null() {
            return Err(io::Error::last_os_error().into());
        }
        let existed = unsafe { GetLastError() } == ERROR_ALREADY_EXISTS;
        // SAFETY: the call returned an owned handle, closed once by OwnedHandle.
        let handle = unsafe { OwnedHandle::from_raw_handle(raw) };
        if existed {
            return Err(io::Error::from(io::ErrorKind::AlreadyExists).into());
        }
        let mut limits = JOBOBJECT_EXTENDED_LIMIT_INFORMATION::default();
        limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        // SAFETY: the information class and byte count match the initialized buffer.
        let ok = unsafe {
            SetInformationJobObject(
                raw,
                JobObjectExtendedLimitInformation,
                (&limits as *const JOBOBJECT_EXTENDED_LIMIT_INFORMATION).cast(),
                std::mem::size_of_val(&limits) as u32,
            )
        };
        if ok == 0 {
            return Err(io::Error::last_os_error().into());
        }
        Ok(Self { handle })
    }

    fn stop(&self) -> PyResult<()> {
        // SAFETY: self owns the handle for the entire call.
        if unsafe { TerminateJobObject(self.handle.as_raw_handle(), 1) } == 0 {
            return Err(io::Error::last_os_error().into());
        }
        Ok(())
    }
}

#[pyfunction]
pub(crate) fn compiler_args(
    source: std::path::PathBuf,
    exe: std::path::PathBuf,
    charset: &str,
    standard: &str,
    compile_only: bool,
) -> Vec<String> {
    let mut args = vec![format!("-finput-charset={charset}"), "-g".into()];
    let c = source
        .extension()
        .is_some_and(|s| s.eq_ignore_ascii_case("c"));
    if !c && !standard.is_empty() {
        args.push(format!("-std={standard}"));
    }
    if compile_only {
        args.extend([
            "-c".into(),
            source.display().to_string(),
            "-o".into(),
            exe.with_extension("o").display().to_string(),
        ]);
    } else {
        args.extend([
            "-static-libgcc".into(),
            "-o".into(),
            exe.display().to_string(),
            source.display().to_string(),
        ]);
    }
    args
}
