mod editor;
mod encoding;
mod job;
mod mi;
use pyo3::prelude::*;
use std::fs::{File, OpenOptions};
use std::io::{self, Read, Seek, Write};
use std::path::PathBuf;

fn overwrite(f: &mut File, data: &[u8]) -> io::Result<()> {
    f.rewind()?;
    f.write_all(data)?;
    f.set_len(data.len() as u64)?;
    f.sync_all()
}

#[pyfunction]
#[pyo3(signature = (path, expected, data))]
fn save_bytes(path: PathBuf, expected: Option<&[u8]>, data: &[u8]) -> PyResult<()> {
    let Some(original) = expected else {
        let mut file = OpenOptions::new().write(true).create_new(true).open(path)?;
        return Ok(overwrite(&mut file, data)?);
    };
    let mut file = OpenOptions::new().read(true).write(true).open(path)?;
    let mut disk = Vec::new();
    file.read_to_end(&mut disk)?;
    if disk != original {
        return Err(pyo3::exceptions::PyOSError::new_err(
            "磁盘文件已被其他程序修改，已停止保存。请另存为新文件后核对差异。",
        ));
    }
    if let Err(err) = overwrite(&mut file, data) {
        let message = match overwrite(&mut file, original) {
            Ok(()) => format!("写入失败，已恢复原内容。{err}"),
            Err(restore) => {
                format!("写入失败（{err}），恢复失败（{restore}）。请立即另存为新文件。")
            }
        };
        return Err(pyo3::exceptions::PyOSError::new_err(message));
    }
    Ok(())
}

#[pymodule]
fn cppstudio_native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(encoding::read_bytes, m)?)?;
    m.add_function(wrap_pyfunction!(encoding::inspect_bytes, m)?)?;
    m.add_function(wrap_pyfunction!(encoding::analyze_segments, m)?)?;
    m.add_function(wrap_pyfunction!(encoding::gbk_outside_report, m)?)?;
    m.add_function(wrap_pyfunction!(encoding::encode_body, m)?)?;
    m.add_function(wrap_pyfunction!(encoding::decode_body, m)?)?;
    m.add_class::<editor::Brackets>()?;
    m.add_class::<editor::SearchIndex>()?;
    m.add_class::<mi::MiSession>()?;
    m.add_function(wrap_pyfunction!(editor::replace_all, m)?)?;
    m.add_class::<job::ProcessJob>()?;
    m.add_function(wrap_pyfunction!(job::compiler_args, m)?)?;
    m.add_function(wrap_pyfunction!(save_bytes, m)?)?;
    Ok(())
}
