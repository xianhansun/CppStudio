//! Join the editor-owned job before starting any compiler or user process.
use std::os::windows::{
    ffi::OsStrExt,
    io::{AsHandle, FromRawHandle, OwnedHandle},
    process::CommandExt,
};
use std::{env, fs::File, io, process::Command};

extern "C" {
    fn _getch() -> i32;
}
use windows_sys::Win32::System::{
    JobObjects::{AssignProcessToJobObject, OpenJobObjectW},
    SystemServices::JOB_OBJECT_ASSIGN_PROCESS,
    Threading::{GetCurrentProcess, CREATE_NO_WINDOW},
};

fn run() -> io::Result<i32> {
    let mut args = env::args_os().skip(1);
    let missing = || io::Error::from(io::ErrorKind::InvalidInput);
    let name: Vec<u16> = args
        .next()
        .ok_or_else(missing)?
        .encode_wide()
        .chain([0])
        .collect();
    let mode = args.next().ok_or_else(missing)?;
    let program = args.next().ok_or_else(missing)?;
    // SAFETY: name is terminated. Only join the current process to the editor's job.
    let raw = unsafe { OpenJobObjectW(JOB_OBJECT_ASSIGN_PROCESS, 0, name.as_ptr()) };
    if raw.is_null() {
        return Err(io::Error::last_os_error());
    }
    let handle = unsafe { OwnedHandle::from_raw_handle(raw) };
    if unsafe { AssignProcessToJobObject(raw, GetCurrentProcess()) } == 0 {
        return Err(io::Error::last_os_error());
    }
    drop(handle);
    let status = if mode == "panel" {
        Command::new(program)
            .args(args)
            .creation_flags(CREATE_NO_WINDOW)
            .status()?
    } else if mode == "console" {
        let log = args.next().ok_or_else(missing)?;
        let output = File::create_new(&log)?;
        let result = Command::new(program)
            .stdout(output.try_clone()?)
            .stderr(output)
            .status()?;
        // Replay the original bytes through the console handle (including CP936).
        let mut screen = File::from(io::stdout().as_handle().try_clone_to_owned()?);
        io::copy(&mut File::open(log)?, &mut screen)?;
        println!("\n[Program finished. Press any key to close...]");
        // SAFETY: the CRT reads one console key, without a caller-provided buffer.
        unsafe {
            _getch();
        }
        result
    } else {
        return Err(missing());
    };
    Ok(status.code().unwrap_or(1))
}

fn main() {
    std::process::exit(run().unwrap_or_else(|err| {
        eprintln!("CppStudio runner: {err}");
        32001
    }));
}
